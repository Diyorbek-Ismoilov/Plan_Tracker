from django.contrib import admin

from .models import Plan, Task


class TaskInline(admin.TabularInline):
    model = Task
    extra = 0


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ["__str__", "subject", "status", "created_at"]
    list_filter = ["status", "subject"]
    inlines = [TaskInline]
