from datetime import timedelta
from django.utils import timezone
from django.shortcuts import render

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import Avg, Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import CommentForm, RecipeForm
from .models import Category, Comment, Rating, Recipe, ModerationAttempt

from django_ratelimit.decorators import ratelimit
from django.utils.decorators import method_decorator


def is_ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _check_moderation_limits(user, exclude_recipe_pk=None):
    """Проверяет лимиты на отправку рецепта на модерацию.
    Возвращает (True, None) если можно, или (False, "текст ошибки") если нельзя.

    Проверяет:
    1. Лимит активных pending (2/5/10 по тарифу).
    2. Лимит попыток отправки за календарные сутки (5/12/20 по тарифу).
    """
    today = timezone.localdate()

    # 1. Активные pending
    active_pending_qs = Recipe.objects.filter(
        author=user, status=Recipe.Status.PENDING
    )
    if exclude_recipe_pk:
        active_pending_qs = active_pending_qs.exclude(pk=exclude_recipe_pk)
    active_count = active_pending_qs.count()
    if active_count >= user.max_pending:
        return False, (
            f"У вас уже {active_count} рецепт(ов) на модерации. "
            f"Максимум для вашего тарифа — {user.max_pending}. "
            f"Дождитесь проверки модератором."
        )

    # 2. Попытки за сегодня
    attempts_today = ModerationAttempt.objects.filter(
        user=user, created_at__date=today
    ).count()
    if attempts_today >= user.max_attempts_per_day:
        return False, (
            f"Лимит отправок на модерацию на сегодня исчерпан "
            f"({user.max_attempts_per_day} раз). Попробуйте завтра."
        )

    return True, None


class AjaxLoginRequiredMixin(LoginRequiredMixin):
    def handle_no_permission(self):
        if is_ajax(self.request):
            return JsonResponse({"ok": False, "error": "login_required"}, status=401)
        return super().handle_no_permission()


class RecipeListView(ListView):
    model = Recipe
    template_name = "recipes/recipe_list.html"
    context_object_name = "recipes"
    paginate_by = 12

    def get_queryset(self):
        queryset = (
            Recipe.objects
            .filter(status=Recipe.Status.PUBLISHED)
            .annotate(
                avg_rating=Avg("ratings__value"),
                count_ratings=Count("ratings")
            )
            .select_related("author", "category")
            .order_by("-created_at")
        )
        category_slug = self.request.GET.get("category")
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        query = self.request.GET.get("q")
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query) |
                Q(description__icontains=query) |
                Q(ingredients__icontains=query)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.all()
        context["current_category"] = self.request.GET.get("category", "")
        context["search_query"] = self.request.GET.get("q", "")
        return context


class RecipeDetailView(DetailView):
    model = Recipe
    template_name = "recipes/recipe_detail.html"
    context_object_name = "recipe"
    slug_url_kwarg = "slug"

    def get_queryset(self):
        qs = Recipe.objects.select_related("author", "category")
        if self.request.user.is_authenticated:
            return qs.filter(Q(status=Recipe.Status.PUBLISHED) | Q(author=self.request.user))
        return qs.filter(status=Recipe.Status.PUBLISHED)

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        if obj.status == Recipe.Status.PUBLISHED:
            Recipe.objects.filter(pk=obj.pk).update(views_count=F("views_count") + 1)
            obj.refresh_from_db()
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Аннотируем рейтинг в похожих рецептах — чтобы звёзды работали в карточках
        context["similar_recipes"] = (
            Recipe.objects
            .filter(category=self.object.category, status=Recipe.Status.PUBLISHED)
            .exclude(pk=self.object.pk)
            .annotate(
                avg_rating=Avg("ratings__value"),
                count_ratings=Count("ratings")
            )
            .select_related("author", "category")
            .order_by("-created_at")[:3]
        )

        context["comments"] = (
            self.object.comments
            .select_related("author")
            .order_by("created_at")
        )
        context["comment_form"] = CommentForm()

        user_rating = 0
        if self.request.user.is_authenticated:
            rating_obj = self.object.ratings.filter(user=self.request.user).first()
            if rating_obj:
                user_rating = rating_obj.value
        context["user_rating"] = user_rating

        return context


class RecipeTogglePublishView(LoginRequiredMixin, View):
    """Переключение статуса рецепта."""

    def post(self, request, slug):
        recipe = get_object_or_404(Recipe, slug=slug)

        # Проверка прав
        if request.user != recipe.author and not request.user.is_superuser:
            messages.error(request, "Вы не можете менять статус чужого рецепта.")
            return redirect(recipe.get_absolute_url())

        # --- АДМИН: может всё ---
        if request.user.is_superuser:
            if recipe.status == Recipe.Status.PUBLISHED:
                recipe.status = Recipe.Status.DRAFT
                # published_at не обнуляем (слот потрачен)
                messages.info(request, f"Рецепт «{recipe.title}» снят с публикации.")
            else:
                recipe.status = Recipe.Status.PUBLISHED
                if not recipe.published_at:
                    recipe.published_at = timezone.now()
                messages.success(request, f"Рецепт «{recipe.title}» опубликован!")
            recipe.save()
            return redirect(recipe.get_absolute_url())

        # --- АВТОР (не админ) ---

        # Снять с публикации
        if recipe.status == Recipe.Status.PUBLISHED:
            recipe.status = Recipe.Status.DRAFT
            recipe.save()
            messages.info(request, f"Рецепт «{recipe.title}» снят с публикации (черновик).")
            return redirect(recipe.get_absolute_url())

        # Уже на модерации — ничего не делаем
        if recipe.status == Recipe.Status.PENDING:
            messages.warning(request, "Рецепт уже на модерации. Дождитесь проверки.")
            return redirect(recipe.get_absolute_url())

        # draft или rejected → на модерацию с проверкой лимитов
        can_send, error = _check_moderation_limits(request.user, exclude_recipe_pk=recipe.pk)
        if not can_send:
            messages.error(request, error)
            return redirect(recipe.get_absolute_url())

        recipe.status = Recipe.Status.PENDING
        recipe.save()
        ModerationAttempt.objects.create(recipe=recipe, user=request.user)
        messages.success(request, f"Рецепт «{recipe.title}» отправлен на модерацию.")
        return redirect(recipe.get_absolute_url())


@method_decorator(ratelimit(key='user', rate='1/2m', method='POST', block=False), name='dispatch')
class RecipeCreateView(LoginRequiredMixin, CreateView):
    """Создание рецепта."""
    model = Recipe
    form_class = RecipeForm
    template_name = "recipes/recipe_form.html"

    def form_valid(self, form):
        form.instance.author = self.request.user
        action = self.request.POST.get("action")

        # 1. Черновик — без проверок и без отправки на модерацию
        if action == "draft":
            form.instance.status = Recipe.Status.DRAFT
            messages.info(self.request, f"Рецепт «{form.instance.title}» сохранён в черновики.")
            return super().form_valid(form)

        # 2. VIP — сразу публикуется, но лимит публикаций проверить
        if self.request.user.is_vip:
            today = timezone.localdate()
            published_today = Recipe.objects.filter(
                author=self.request.user,
                published_at__date=today,
            ).count()
            if published_today >= self.request.user.max_published_per_day:
                messages.error(
                    self.request,
                    f"Лимит публикаций на сегодня исчерпан "
                    f"({self.request.user.max_published_per_day}). Попробуйте завтра."
                )
                return self.form_invalid(form)

            form.instance.status = Recipe.Status.PUBLISHED
            form.instance.published_at = timezone.now()
            messages.success(self.request, f"Рецепт «{form.instance.title}» опубликован!")
            return super().form_valid(form)

        # 3. Обычный юзер — проверяем лимиты и отправляем на модерацию
        can_send, error = _check_moderation_limits(self.request.user)
        if not can_send:
            messages.error(self.request, error)
            return self.form_invalid(form)

        form.instance.status = Recipe.Status.PENDING
        response = super().form_valid(form)

        # Логируем попытку
        ModerationAttempt.objects.create(recipe=self.object, user=self.request.user)
        messages.success(self.request, f"Рецепт «{self.object.title}» отправлен на модерацию.")
        return response

    def dispatch(self, request, *args, **kwargs):
        if getattr(request, 'limited', False):
            messages.warning(
                request,
                "Слишком часто! Создавать рецепты можно не чаще 1 раза в 2 минуты."
            )
            return redirect("recipes:recipe_list")

        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        return self.object.get_absolute_url()


class RecipeUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    """Редактирование рецепта."""
    model = Recipe
    form_class = RecipeForm
    template_name = "recipes/recipe_form.html"
    raise_exception = True

    def test_func(self):
        return self.request.user == self.get_object().author

    def form_valid(self, form):
        action = self.request.POST.get("action")
        old_status = self.get_object().status  # статус ДО сохранения

        # 1. Черновик
        if action == "draft":
            form.instance.status = Recipe.Status.DRAFT
            messages.info(self.request, f"Рецепт «{form.instance.title}» сохранён в черновики.")
            return super().form_valid(form)

        # 2. VIP публикует сразу (с проверкой лимита публикаций)
        if self.request.user.is_vip:
            today = timezone.localdate()
            published_today = Recipe.objects.filter(
                author=self.request.user,
                published_at__date=today,
            ).exclude(pk=form.instance.pk).count()
            if published_today >= self.request.user.max_published_per_day:
                messages.error(
                    self.request,
                    f"Лимит публикаций на сегодня исчерпан ({self.request.user.max_published_per_day})."
                )
                return self.form_invalid(form)

            form.instance.status = Recipe.Status.PUBLISHED
            if not form.instance.published_at:
                form.instance.published_at = timezone.now()
            messages.success(self.request, f"Рецепт «{form.instance.title}» опубликован!")
            return super().form_valid(form)

        # 3. Обычный юзер: разные сценарии в зависимости от старого статуса

        # 3.1. Редактирует уже отправленный на модерацию → не создаём новую попытку
        if old_status == Recipe.Status.PENDING:
            form.instance.status = Recipe.Status.PENDING
            messages.info(self.request, f"Рецепт «{form.instance.title}» обновлён (уже на модерации).")
            return super().form_valid(form)

        # 3.2. Редактирует опубликованный → оставляем published
        if old_status == Recipe.Status.PUBLISHED:
            form.instance.status = Recipe.Status.PUBLISHED
            messages.success(self.request, f"Рецепт «{form.instance.title}» обновлён.")
            return super().form_valid(form)

        # 3.3. Был draft или rejected → проверяем лимиты и отправляем на модерацию
        can_send, error = _check_moderation_limits(
            self.request.user, exclude_recipe_pk=form.instance.pk
        )
        if not can_send:
            messages.error(self.request, error)
            return self.form_invalid(form)

        form.instance.status = Recipe.Status.PENDING
        response = super().form_valid(form)
        ModerationAttempt.objects.create(recipe=self.object, user=self.request.user)
        messages.success(self.request, f"Рецепт «{self.object.title}» отправлен на модерацию.")
        return response

    def get_success_url(self):
        return self.object.get_absolute_url()


class RecipeDeleteView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    model = Recipe
    template_name = "recipes/recipe_confirm_delete.html"
    success_url = reverse_lazy("recipes:recipe_list")
    raise_exception = True

    def test_func(self):
        return self.request.user == self.get_object().author

    def form_valid(self, form):
        title = self.object.title
        response = super().form_valid(form)
        messages.warning(self.request, f"Рецепт «{title}» удалён.")
        return response


def _render_comment_card(request, comment):
    return render_to_string(
        "recipes/includes/comment_card.html",
        {"comment": comment, "recipe": comment.recipe, "user": request.user},
        request=request,
    )


class CommentCreateView(AjaxLoginRequiredMixin, View):
    @method_decorator(ratelimit(key="user", rate="1/7s", method="POST", block=False))
    def post(self, request, slug):
        recipe = get_object_or_404(Recipe, slug=slug)

        if getattr(request, "limited", False):
            msg = "Слишком часто! Подождите 7 секунд перед следующим комментарием."
            if is_ajax(request):
                return JsonResponse(
                    {"ok": False, "error": msg, "errors": {"__all__": [msg]}},
                    status=429,
                )
            messages.warning(request, msg)
            return redirect(recipe.get_absolute_url() + "#comments")

        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.author = request.user
            comment.recipe = recipe
            comment.save()
            if is_ajax(request):
                return JsonResponse({"ok": True, "html": _render_comment_card(request, comment)})
            messages.success(request, "Комментарий добавлен.")
            return redirect(recipe.get_absolute_url() + f"#comment-{comment.pk}")
        if is_ajax(request):
            return JsonResponse({"ok": False, "errors": form.errors}, status=400)
        messages.error(request, "Не удалось добавить комментарий.")
        return redirect(recipe.get_absolute_url() + "#comments")


class CommentUpdateView(AjaxLoginRequiredMixin, View):
    def post(self, request, pk):
        comment = get_object_or_404(Comment, pk=pk)
        if request.user != comment.author:
            if is_ajax(request):
                return JsonResponse({"ok": False, "error": "forbidden"}, status=403)
            messages.error(request, "Вы не можете редактировать чужой комментарий.")
            return redirect(comment.recipe.get_absolute_url() + f"#comment-{comment.pk}")
        form = CommentForm(request.POST, instance=comment)
        if form.is_valid():
            form.save()
            if is_ajax(request):
                return JsonResponse({"ok": True, "html": _render_comment_card(request, comment)})
            messages.success(request, "Комментарий обновлён.")
            return redirect(comment.recipe.get_absolute_url() + f"#comment-{comment.pk}")
        if is_ajax(request):
            return JsonResponse({"ok": False, "errors": form.errors}, status=400)
        messages.error(request, "Не удалось обновить комментарий.")
        return redirect(comment.recipe.get_absolute_url() + "#comments")


class CommentDeleteView(AjaxLoginRequiredMixin, View):
    def post(self, request, pk):
        comment = get_object_or_404(Comment, pk=pk)
        can_delete = request.user == comment.author or request.user == comment.recipe.author
        if not can_delete:
            if is_ajax(request):
                return JsonResponse({"ok": False, "error": "forbidden"}, status=403)
            messages.error(request, "Вы не можете удалить этот комментарий.")
            return redirect(comment.recipe.get_absolute_url() + f"#comment-{comment.pk}")
        recipe_url = comment.recipe.get_absolute_url()
        comment.delete()
        if is_ajax(request):
            return JsonResponse({"ok": True})
        messages.success(request, "Комментарий удалён.")
        return redirect(recipe_url + "#comments")


class RatingCreateOrUpdateView(AjaxLoginRequiredMixin, View):
    def post(self, request, slug):
        recipe = get_object_or_404(Recipe, slug=slug)
        try:
            value = int(request.POST.get("value", 0))
        except (TypeError, ValueError):
            value = 0
        if not 1 <= value <= 5:
            return JsonResponse({"ok": False, "error": "invalid_value"}, status=400)
        Rating.objects.update_or_create(
            recipe=recipe,
            user=request.user,
            defaults={"value": value},
        )
        return JsonResponse({
            "ok": True,
            "avg": recipe.rating_avg,
            "count": recipe.rating_count,
            "user_value": value,
        })


def ratelimited_view(request, exception):
    """Кастомный ответ при превышении лимита.
        p.s. пока не используется никак..."""
    if is_ajax(request):
        return JsonResponse(
            {"ok": False, "errors": {"text": ["Слишком часто. Попробуйте позже."]}},
            status=429
        )
    # Для обычных POST-запросов (без JS) показываем простую страницу
    return render(request, "429.html", status=429)