from django.urls import path
from .section_staff_views import SectionStaffView
from .views import (
    BatchStudentView,
    CourseCreateView,
    CourseDeleteView,
    CourseDetailView,
    CourseListView,
    SectionCreateView,
)


app_name = "courses"
urlpatterns = [
    path("", CourseListView.as_view(), name="list"),
    path("create/", CourseCreateView.as_view(), name="create"),
    path("students/batch/", BatchStudentView.as_view(), name="batch_students"),
    path("<int:pk>/", CourseDetailView.as_view(), name="detail"),
    path("<int:pk>/staff/", SectionStaffView.as_view(), name="section_staff"),
    path("<int:pk>/sections/add/", SectionCreateView.as_view(), name="add_section"),
    path("<int:pk>/delete/", CourseDeleteView.as_view(), name="delete"),
]
