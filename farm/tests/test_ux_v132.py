from io import BytesIO
from urllib.parse import unquote
from django.utils import timezone
from openpyxl import load_workbook
from .factories import FarmTestCase
from farm.models import CareTask


class ReadabilityTests(FarmTestCase):
    def sign(self):
        self.client.force_login(self.owner)
        session = self.client.session
        session['farm_id'] = self.farm.pk
        session.save()

    def test_global_font_control_and_modal(self):
        self.sign()
        for route in ('/', '/care/tasks/', '/reports/', '/people/payroll/', '/people/attendance/'):
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertContains(response, 'id="farm-font-size"')
                self.assertContains(response, 'readability.css?v=13.2')
                self.assertContains(response, 'readability.js?v=13.2')
        response = self.client.get('/operations/new/transfer/?modal=1')
        self.assertNotContains(response, 'id="farm-font-size"')
        self.assertContains(response, 'readability.js?v=13.2')

    def test_care_task_table_and_filter(self):
        self.sign()
        task = CareTask.objects.create(farm=self.farm, batch=self.batch, title='Đổ bột', date=timezone.localdate(), created_by=self.owner)
        task.assignees.add(self.employee_membership)
        response = self.client.get('/care/tasks/')
        self.assertContains(response, 'class="task-table"')
        self.assertContains(response, 'class="task-date-filter"')
        self.assertContains(response, 'Đổ bột')
        self.assertContains(response, 'Đang thực hiện')
        self.assertContains(response, f'/care/tasks/{task.pk}/')

    def test_all_excel_filenames_and_workbooks(self):
        self.sign()
        labels = {
            'batches/':'Danh sách đàn vật nuôi', 'batches/?tab=history':'Danh sách đàn đã kết thúc',
            'inventory/':'Tồn kho vật tư', 'stock/':'Lịch sử nhập xuất kho',
            'operations/':'Lịch sử nhập xuất đàn', 'operations/?group=stock':'Lịch sử nhập xuất kho',
            'operations/?group=finance':'Sổ thu chi', 'finance/':'Sổ thu chi',
            'reports/':'Báo cáo trang trại', 'reports/?tab=livestock':'Báo cáo chăn nuôi',
            'reports/?tab=stock':'Báo cáo kho vật tư', 'reports/?tab=care':'Báo cáo chăm sóc',
            'reports/?tab=finance':'Báo cáo tài chính', 'payroll/':'Bảng lương',
            'people/':'Danh sách nhân sự', 'care/':'Nhật ký chăm sóc', 'incidents/':'Theo dõi sự cố',
            'audit/':'Lịch sử hoạt động', 'areas/':'Danh sách khu vực và khu nuôi',
            'species/':'Danh mục loài', 'breeds/':'Danh mục giống', 'categories/':'Danh mục thu chi',
            'fields/':'Biểu mẫu tùy chỉnh',
        }
        for route,label in labels.items():
            with self.subTest(route=route):
                r = self.client.get('/export/'+route)
                self.assertEqual(r.status_code, 200)
                prefix = "attachment; filename*=utf-8''"
                self.assertTrue(r['Content-Disposition'].startswith(prefix))
                self.assertEqual(unquote(r['Content-Disposition'][len(prefix):]), f'{label} - {timezone.localdate():%d-%m-%Y}.xlsx')
                self.assertEqual(load_workbook(BytesIO(r.content)).active['A1'].value,self.farm.name)
