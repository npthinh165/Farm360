from datetime import timedelta
from decimal import Decimal

from django.test import RequestFactory
from django.utils import timezone

from farm.models import Batch, CareLog, Operation
from farm.reporting import balance_rows
from farm.services import review_operation, save_care, submit_operation
from farm.views import build_reports
from .factories import FarmTestCase


class ReportLedgerTests(FarmTestCase):
    def approve(self, op):
        submit_operation(op, self.owner)
        review_operation(op, self.owner, 'approve')
        op.refresh_from_db()
        return op

    def test_date_range_retains_original_until_later_reversal(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        Batch.objects.filter(pk=self.batch.pk).update(start_date=yesterday - timedelta(days=1))
        self.batch.refresh_from_db()
        op = self.approve(self.operation('loss', user=self.owner, quantity=5, date=yesterday))
        correction = self.operation('loss', user=self.owner, correction_of=op, quantity=op.quantity, unit_price=op.unit_price,
            amount=op.amount, description='Đảo vào hôm nay')
        self.approve(correction)
        self.batch.refresh_from_db()
        rows = balance_rows([self.batch], Operation.objects.filter(farm=self.farm), 'batches', yesterday, yesterday)
        self.assertEqual(rows[0][-1], 95)
        today_rows = balance_rows([self.batch], Operation.objects.filter(farm=self.farm), 'batches', timezone.localdate(), timezone.localdate())
        self.assertEqual(today_rows[0][1], 95)
        self.assertEqual(today_rows[0][-1], 100)

    def test_pending_loss_not_reported(self):
        op = self.operation('loss', quantity=30)
        submit_operation(op, self.employee)
        rows = balance_rows([self.batch], Operation.objects.filter(farm=self.farm), 'batches')
        self.assertEqual(rows[0][-1], 100)
        self.assertEqual(rows[0][3], 0)

    def test_cycle_initial_quantity_not_present_before_cycle_starts(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        rows = balance_rows([self.batch], Operation.objects.filter(farm=self.farm), 'batches', end=yesterday)
        self.assertEqual(rows[0][1:], (0, 0, 0, 0))

    def test_cycle_initial_quantity_counted_as_increase_in_start_period(self):
        today = timezone.localdate()
        rows = balance_rows([self.batch], Operation.objects.filter(farm=self.farm), 'batches', today, today)
        self.assertEqual(rows[0][1:], (0, 100, 0, 100))
        request = RequestFactory().get('/reports/', {'from': today.isoformat(), 'to': today.isoformat()})
        request.user = self.owner
        request.membership = self.owner_membership
        batch_row = next(row for row in build_reports(request)[0]['rows'] if row['url'] == f'/batches/{self.batch.pk}/')
        self.assertEqual(batch_row['cells'][2]['text'], '100')

    def test_operation_cannot_precede_cycle_start(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            submit_operation(self.operation(date=timezone.localdate() - timedelta(days=1)), self.employee)

    def test_destination_scope_report_includes_incoming_transfer(self):
        self.outside_batch.breed = self.breed
        self.outside_batch.save()
        self.approve(self.operation('transfer', user=self.owner, target_batch=self.outside_batch, quantity=5))
        self.manager_membership.areas.set([self.other_area])
        request = RequestFactory().get('/reports/')
        request.user = self.manager
        request.membership = self.manager_membership
        report = build_reports(request)[0]
        self.assertEqual(len(report['rows']), 1)
        cells = report['rows'][0]['cells']
        self.assertEqual(cells[1]['text'], '20')
        self.assertEqual(cells[5]['text'], '5')
        self.assertEqual(cells[-1]['text'], '25')

    def test_zero_stock_count_preserves_signed_adjustment(self):
        self.approve(self.operation('stock_count', user=self.owner, quantity=0))
        self.item.refresh_from_db()
        rows = balance_rows([self.item], Operation.objects.filter(farm=self.farm), 'inventory')
        self.assertEqual(rows[0][1], 200)
        self.assertEqual(rows[0][3], 200)
        self.assertEqual(rows[0][-1], 0)

    def test_consumption_summary_adds_logs_without_deducting_stock_again(self):
        issue = self.approve(self.operation('stock_out', user=self.owner, batch=self.batch, quantity=50))
        for amount in (20, 30):
            save_care(CareLog(farm=self.farm, batch=self.batch, kind='feeding', stock_issue=issue,
                quantity=amount, note='Cho ăn trong kỳ', created_by=self.employee), self.employee)
        request = RequestFactory().get('/reports/')
        request.user = self.owner
        request.membership = self.owner_membership
        summary = next(report for report in build_reports(request) if report['title'] == 'Tổng vật tư đã sử dụng')
        self.assertEqual(len(summary['rows']), 1)
        self.assertEqual(summary['rows'][0]['cells'][2]['text'], '50')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 150)
