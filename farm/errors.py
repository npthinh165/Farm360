from django.shortcuts import render
from django.http import JsonResponse


def ajax_error(request, status, code, message):
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"code": code, "message": message}, status=status)
    return None

def forbidden(request, exception=None):
    response = ajax_error(request, 403, "permission_denied", str(exception) if exception and str(exception) else "Bạn chưa có quyền thực hiện thao tác này.")
    if response is not None:
        return response
    return render(request,'farm/error.html',{'status':403,'page_title':'Không có quyền truy cập',
        'error_title':'Bạn chưa có quyền thực hiện thao tác này','error_text':'Kiểm tra trang trại hiện hành hoặc liên hệ chủ trang trại để được hỗ trợ.'},status=403)

def not_found(request, exception=None):
    response = ajax_error(request, 404, "not_found", "Không tìm thấy đường dẫn hoặc bản ghi trong phạm vi được phép.")
    if response is not None:
        return response
    return render(request,'farm/error.html',{'status':404,'page_title':'Không tìm thấy trang',
        'error_title':'Không tìm thấy trang trong phạm vi của bạn','error_text':'Đường dẫn có thể đã thay đổi hoặc không còn khả dụng. Bạn có thể quay về tổng quan.'},status=404)

def server_error(request):
    return render(request,'farm/error.html',{'status':500,'page_title':'Chưa xử lý được yêu cầu',
        'error_title':'Hệ thống chưa xử lý được yêu cầu','error_text':'Hãy thử lại sau. Nếu đang gửi phiếu, kiểm tra lịch sử trước khi tạo phiếu mới.'},status=500)

def csrf_failure(request, reason=''):
    response = ajax_error(request, 403, 'csrf_failed', 'Mã bảo vệ biểu mẫu không còn hợp lệ. Hãy mở lại biểu mẫu trong cùng địa chỉ website sau khi kiểm tra phiên đăng nhập.')
    if response is not None:
        return response
    return render(request,'farm/error.html',{'status':403,'page_title':'Phiên biểu mẫu đã hết hạn',
        'error_title':'Phiên biểu mẫu cần được làm mới','error_text':'Tải lại trang và đăng nhập nếu cần, rồi gửi lại biểu mẫu.'},status=403)
