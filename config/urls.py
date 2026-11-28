from django.urls import include, path

urlpatterns = [path('', include('farm.urls'))]
handler403 = 'farm.errors.forbidden'
handler404 = 'farm.errors.not_found'
handler500 = 'farm.errors.server_error'
