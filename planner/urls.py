from django.urls import path

from . import views

app_name = "planner"

urlpatterns = [
    path("", views.choose_subjects, name="choose"),
    path("language/", views.set_language, name="language"),
    path("plans/", views.dashboard, name="dashboard"),
    path("plans/<int:pk>/", views.plan_detail, name="plan"),
    path("plans/<int:pk>/setup/", views.setup, name="setup"),
    path("plans/<int:pk>/setup/choice/", views.setup_choice, name="setup_choice"),
    path("plans/<int:pk>/setup/answers/", views.setup_answers, name="setup_answers"),
    path("plans/<int:pk>/setup/review/", views.setup_review, name="setup_review"),
    path("plans/<int:pk>/setup/accept/", views.setup_accept, name="setup_accept"),
    path("plans/<int:pk>/setup/back/", views.setup_back, name="setup_back"),
    path("plans/<int:pk>/days/<int:day>/check/", views.day_check, name="day_check"),
    path("plans/<int:pk>/days/<int:day>/story/", views.day_story, name="day_story"),
    path("plans/<int:pk>/tutor/", views.tutor, name="tutor"),
    path("plans/<int:pk>/delete/", views.delete_plan, name="delete"),
    path("tasks/<int:pk>/video/", views.video, name="video"),
    path("tasks/<int:pk>/toggle/", views.toggle_task, name="toggle"),
]
