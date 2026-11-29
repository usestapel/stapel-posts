from django.contrib import admin

from .models import Post, PostStateChange


class PostStateChangeInline(admin.TabularInline):
    model = PostStateChange
    extra = 0
    can_delete = False
    readonly_fields = ("from_state", "to_state", "actor_id", "note", "created_at")


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("id", "scope_key", "kind", "title", "author_id", "status", "state", "created_at")
    list_filter = ("kind", "status", "state")
    search_fields = ("title", "body", "author_id", "scope_key")
    readonly_fields = ("created_at", "edited_at", "updated_at", "state_changed_at")
    inlines = [PostStateChangeInline]
