from django.contrib.auth import views as auth
from django.urls import path
from . import views
from .authentication import FarmAuthenticationForm
from . import account_security
from . import screens, livestock_ui, payroll, tasks

urlpatterns = [
    path('ui/loss-history/', views.loss_history_json),
    path('ui/local-dates/', views.local_dates_json),
    path('', screens.dashboard, name='dashboard'),
    path('onboarding/', screens.onboarding, name='onboarding'),
    path('accounts/login/', auth.LoginView.as_view(template_name='registration/login.html', authentication_form=FarmAuthenticationForm), name='login'),
    path('accounts/recover-staff/', account_security.recover_staff, name='recover_staff'),
    path('people/<int:pk>/access/', account_security.manage_access, name='manage_access'),
    path('accounts/logout/', auth.LogoutView.as_view(), name='logout'),
    path('accounts/register/', views.register, name='register'),
    path('accounts/profile/', views.profile, name='profile'),
    path('accounts/password/', account_security.FarmPasswordChangeView.as_view(template_name='registration/form.html', success_url='/accounts/password/done/', extra_context={'title': 'Đổi mật khẩu', 'submit_label': 'Đổi mật khẩu'}), name='password_change'),
    path('accounts/password/done/', auth.PasswordChangeDoneView.as_view(template_name='registration/done.html', extra_context={'title': 'Đã đổi mật khẩu', 'message': 'Mật khẩu của bạn đã được cập nhật.'}), name='password_change_done'),
    path('accounts/password-reset/', auth.PasswordResetView.as_view(template_name='registration/form.html', email_template_name='registration/password_reset_email.html', subject_template_name='registration/password_reset_subject.txt', success_url='/accounts/password-reset/done/', extra_context={'title': 'Khôi phục mật khẩu', 'submit_label': 'Gửi hướng dẫn'}), name='password_reset'),
    path('accounts/password-reset/done/', auth.PasswordResetDoneView.as_view(template_name='registration/done.html', extra_context={'title': 'Kiểm tra email', 'message': 'Nếu email khớp tài khoản, hướng dẫn khôi phục đã được gửi. Môi trường local in liên kết trong cửa sổ server.'}), name='password_reset_done'),
    path('accounts/reset/<uidb64>/<token>/', auth.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html', success_url='/accounts/reset/done/'), name='password_reset_confirm'),
    path('accounts/reset/done/', auth.PasswordResetCompleteView.as_view(template_name='registration/done.html', extra_context={'title': 'Đặt lại mật khẩu thành công', 'message': 'Bạn có thể đăng nhập bằng mật khẩu mới.'}), name='password_reset_complete'),
    path('farms/new/', views.new_farm), path('farms/edit/', views.farm_edit), path('farms/switch/', views.switch_farm),
    path('settings/', screens.settings_view), path('reports/', views.reports_view),
    path('livestock/', livestock_ui.overview, name='livestock'),
    path('livestock/areas/<int:pk>/', livestock_ui.area_detail),
    path('livestock/layout/', livestock_ui.layout, name='farm_layout'),
    path('livestock/layout/background/', livestock_ui.background),
    path('livestock/layout/update/', livestock_ui.layout_update),
    path('finance/', screens.listing, {'resource':'operations'}, name='finance'),
    path('finance/new/', views.operation_new),
    path('finance/new/<str:kind>/', views.operation_new),
    path('finance/<int:pk>/', views.operation_detail),
    path('finance/<int:pk>/edit/', views.operation_new),
    path('inventory/transactions/', screens.listing, {'resource': 'operations','stock':True}),
    path('inventory/transactions/new/', views.operation_new, {'kind':None}),
    path('operations/', screens.listing, {'resource': 'operations'}),
    path('record/', views.operation_new, name='record'),
    path('operations/new/', views.operation_new), path('operations/new/<str:kind>/', views.operation_new),
    path('operations/<int:pk>/', views.operation_detail), path('operations/<int:pk>/edit/', views.operation_new),
    path('incidents/<int:pk>/image/', views.incident_image),
    path('export/<str:resource>/', views.export_excel),
]
urlpatterns += [
    path('care/tasks/', tasks.listing),
    path('care/tasks/new/', tasks.edit),
    path('care/tasks/<int:pk>/', tasks.detail),
    path('care/tasks/<int:pk>/edit/', tasks.edit),
    path('care/tasks/<int:pk>/complete/', tasks.complete),
    path('care/tasks/<int:pk>/delete/',tasks.delete),
    path('people/attendance/', payroll.attendance),
    path('people/attendance/<int:pk>/<str:day>/', payroll.attendance_edit),
    path('people/payroll/', payroll.listing),
    path('people/payroll/new/', payroll.edit),
    path('people/payroll/<int:pk>/edit/', payroll.edit),
    path('people/payroll/<int:pk>/pay/', payroll.pay),
    path('people/payroll/<int:pk>/delete/',payroll.delete_payroll),
    path('people/attendance/<int:pk>/<str:day>/delete/',payroll.delete_attendance),
]
for resource in views.REGISTRY:
    urlpatterns += [
        path(resource + '/', screens.listing, {'resource': resource}),
        path(resource + '/new/', views.edit_record, {'resource': resource}),
        path(resource + '/<int:pk>/', views.detail, {'resource': resource}),
        path(resource + '/<int:pk>/edit/', views.edit_record, {'resource': resource}),
    ]

# Additive route: safe catalog deletion, all V4 URLs above remain unchanged.
urlpatterns += [path('<str:resource>/<int:pk>/delete/', views.delete_catalog, name='delete_catalog')]
