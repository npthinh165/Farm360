from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from farm.models import AuditLog, CareLog, CustomField, Operation
from farm.services import create_default_fields, effective_operations, review_operation, save_care, submit_operation, validate_custom_data
from .factories import FarmTestCase


class ApprovalTests(FarmTestCase):
    def submit(self, kind='loss', user=None, **values):
        actor = user or self.employee
        return submit_operation(self.operation(kind, user=actor, **values), actor)

    def approve(self, kind='loss', user=None, **values):
        return review_operation(self.submit(kind, **values), user or self.owner, 'approve')

    def reversal(self, original, **overrides):
        fields = ('farm', 'area', 'kind', 'batch', 'target_batch', 'animal', 'item', 'category', 'quantity', 'unit_price', 'amount', 'stock_source', 'production_cost')
        values = {name: getattr(original, name) for name in fields}
        values.update(correction_of=original, description='Đảo giao dịch nhập sai', created_by=self.owner)
        values.update(overrides)
        return submit_operation(Operation(**values), self.owner)

    def feed_log(self, issue, quantity, user=None, **values):
        data = dict(farm=self.farm, batch=self.batch, note='Cho ăn theo thực tế', kind='feeding', stock_issue=issue, quantity=Decimal(str(quantity)), created_by=user or self.employee)
        data.update(values)
        return save_care(CareLog(**data), user or self.employee)

    def test_pending_loss_does_not_change_count(self):
        op = self.submit(quantity=15)
        self.batch.refresh_from_db()
        self.assertEqual(op.status, 'pending')
        self.assertEqual(self.batch.current_quantity, 100)

    def test_approved_loss_records_reviewer_and_reduces_count(self):
        op = self.approve(quantity=15)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 85)
        self.assertEqual(op.approved_by, self.owner)
        self.assertIsNotNone(op.approved_at)
        self.assertTrue(AuditLog.objects.filter(object_id=str(op.pk), action='operation.approve').exists())

    def test_approving_twice_has_one_effect_and_one_audit(self):
        op = self.approve(quantity=15)
        review_operation(op, self.owner, 'approve')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 85)
        self.assertEqual(AuditLog.objects.filter(object_id=str(op.pk), action='operation.approve').count(), 1)

    def test_employee_cannot_approve_own_proposal(self):
        op = self.submit()
        with self.assertRaises(PermissionDenied):
            review_operation(op, self.employee, 'approve')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)

    def test_scoped_manager_can_approve_livestock(self):
        self.approve(user=self.manager, quantity=7)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 93)

    def test_rejected_loss_has_no_official_effect(self):
        op = review_operation(self.submit(quantity=15), self.manager, 'reject', 'Số đếm không chính xác')
        self.batch.refresh_from_db()
        self.assertEqual(op.status, 'rejected')
        self.assertEqual(self.batch.current_quantity, 100)
        self.assertFalse(effective_operations().filter(pk=op.pk).exists())

    def test_rejection_requires_explanation(self):
        op = self.submit()
        with self.assertRaises(ValidationError):
            review_operation(op, self.owner, 'reject')
        op.refresh_from_db()
        self.assertEqual(op.status, 'pending')

    def test_requested_supplement_can_be_edited_and_resubmitted(self):
        op = review_operation(self.submit(), self.manager, 'needs_info', 'Đếm lại số lượng')
        op.quantity = Decimal('3')
        op = submit_operation(op, self.employee)
        review_operation(op, self.manager, 'approve')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 97)

    def test_draft_can_be_submitted_then_cancelled_without_effect(self):
        op = submit_operation(self.operation(), self.employee, submit=False)
        self.assertEqual(op.status, 'draft')
        op = review_operation(op, self.employee, 'submit')
        op = review_operation(op, self.employee, 'cancel')
        self.assertEqual(op.status, 'cancelled')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)

    def test_pending_record_cannot_be_silently_edited(self):
        op = self.submit()
        op.quantity = Decimal('9')
        with self.assertRaises(ValidationError):
            submit_operation(op, self.employee)

    def test_oversized_loss_approval_rolls_back(self):
        op = self.submit(quantity=101)
        with self.assertRaises(ValidationError):
            review_operation(op, self.owner, 'approve')
        op.refresh_from_db()
        self.batch.refresh_from_db()
        self.assertEqual(op.status, 'pending')
        self.assertEqual(self.batch.current_quantity, 100)
        self.assertFalse(AuditLog.objects.filter(object_id=str(op.pk), action='operation.approve').exists())

    def test_second_pending_loss_is_checked_against_latest_count(self):
        first, second = self.submit(quantity=70), self.submit(quantity=40)
        review_operation(first, self.owner, 'approve')
        with self.assertRaises(ValidationError):
            review_operation(second, self.owner, 'approve')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 30)

    def test_duplicate_submit_token_returns_original(self):
        first = self.submit()
        repeat = self.operation(idempotency_key=first.idempotency_key)
        returned = submit_operation(repeat, self.employee)
        self.assertEqual(returned.pk, first.pk)
        self.assertEqual(Operation.objects.count(), 1)

    def test_reusing_submit_token_with_changed_payload_is_rejected(self):
        first = self.submit()
        repeat = self.operation(idempotency_key=first.idempotency_key, quantity=9)
        with self.assertRaises(ValidationError):
            submit_operation(repeat, self.employee)

    def test_cross_farm_direct_id_is_rejected_by_service(self):
        with self.assertRaises((PermissionDenied, ValidationError)):
            self.submit(batch=self.foreign_batch)

    def test_unassigned_origin_is_rejected_by_service(self):
        with self.assertRaises(PermissionDenied):
            self.submit(batch=self.outside_batch, area=self.other_area)

    def test_unassigned_transfer_target_is_rejected(self):
        with self.assertRaises(PermissionDenied):
            self.submit('transfer', target_batch=self.outside_batch)

    def test_partial_transfer_preserves_total(self):
        self.approve('transfer', target_batch=self.target, quantity=25)
        self.batch.refresh_from_db()
        self.target.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 75)
        self.assertEqual(self.target.current_quantity, 35)
        self.assertEqual(self.batch.current_quantity + self.target.current_quantity, 110)

    def test_transfer_storage_failure_rolls_back_both_sides(self):
        from farm import services
        op = self.submit('transfer', target_batch=self.target, quantity=25)
        real_save = services._save_balance
        def fail_target(record, fields):
            if record.pk == self.target.pk and record._meta.model_name == 'batch':
                raise RuntimeError('Simulated storage failure')
            return real_save(record, fields)
        with patch('farm.services._save_balance', side_effect=fail_target):
            with self.assertRaises(RuntimeError):
                review_operation(op, self.owner, 'approve')
        self.batch.refresh_from_db()
        self.target.refresh_from_db()
        op.refresh_from_db()
        self.assertEqual((self.batch.current_quantity, self.target.current_quantity), (100, 10))
        self.assertEqual(op.status, 'pending')

    def test_receipt_updates_weighted_average_cost(self):
        self.approve('stock_in', quantity=100, unit_price=18000)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 300)
        self.assertEqual(self.item.average_cost, Decimal('14000.00'))

    def test_pending_receipt_does_not_increase_stock(self):
        self.submit('stock_in', quantity=100, unit_price=18000)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 200)

    def test_stock_issue_cannot_make_inventory_negative(self):
        op = self.submit('stock_out', quantity=201)
        with self.assertRaises(ValidationError):
            review_operation(op, self.owner, 'approve')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 200)

    def test_stock_issue_freezes_actual_cost(self):
        op = self.approve('stock_out', quantity=50, batch=self.batch)
        self.assertEqual(op.unit_price, 12000)
        self.assertEqual(op.amount, 600000)
        self.approve('stock_in', quantity=50, unit_price=20000)
        op.refresh_from_db()
        self.assertEqual(op.unit_price, 12000)

    def test_stock_count_requires_delegated_manager_permission(self):
        op = self.submit('stock_count', quantity=190)
        with self.assertRaises(PermissionDenied):
            review_operation(op, self.manager, 'approve')
        self.manager_membership.grants = ['stock_adjust']
        self.manager_membership.save()
        review_operation(op, self.manager, 'approve')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 190)

    def test_zero_discrepancy_count_is_audited(self):
        op = self.approve('stock_count', quantity=200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 200)
        self.assertEqual(Decimal(op.effects['inventory'][str(self.item.pk)]['quantity']), 0)
        self.assertTrue(AuditLog.objects.filter(action='operation.approve', object_id=str(op.pk)).exists())

    def test_stale_stock_count_cannot_override_new_movement(self):
        count = self.submit('stock_count', quantity=190)
        self.approve('stock_out', quantity=10)
        with self.assertRaises(ValidationError):
            review_operation(count, self.owner, 'approve')
        count.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(count.status, 'pending')
        self.assertEqual(self.item.quantity, 190)

    def test_feed_consumption_never_decrements_inventory_again(self):
        issue = self.approve('stock_out', quantity=100, batch=self.batch)
        self.feed_log(issue, 70)
        self.feed_log(issue, 30)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 100)
        self.assertEqual(issue.care_logs.count(), 2)

    def test_feed_consumption_cannot_exceed_allocation(self):
        issue = self.approve('stock_out', quantity=100, batch=self.batch)
        self.feed_log(issue, 70)
        with self.assertRaises(ValidationError):
            self.feed_log(issue, 31)
        self.assertEqual(issue.care_logs.count(), 1)

    def test_feed_cannot_use_pending_issue(self):
        issue = self.submit('stock_out', quantity=100, batch=self.batch)
        with self.assertRaises(ValidationError):
            self.feed_log(issue, 20)

    def test_feed_cannot_use_another_batch_issue(self):
        issue = self.approve('stock_out', quantity=100, batch=self.batch)
        with self.assertRaises(ValidationError):
            self.feed_log(issue, 20, batch=self.target)

    def test_feed_cannot_precede_allocation_date(self):
        issue = self.approve('stock_out', quantity=100, batch=self.batch)
        with self.assertRaises(ValidationError):
            self.feed_log(issue, 20, date=timezone.now() - timedelta(days=2))

    def test_employee_cannot_edit_other_persons_care_log(self):
        log = save_care(CareLog(farm=self.farm, batch=self.batch, kind='cleaning', note='Vệ sinh', created_by=self.manager), self.manager)
        log.note = 'Đổi nội dung'
        with self.assertRaises(PermissionDenied):
            save_care(log, self.employee)

    def test_normal_care_does_not_require_approval(self):
        log = save_care(CareLog(farm=self.farm, batch=self.batch, kind='cleaning', note='Vệ sinh chuồng', created_by=self.employee), self.employee)
        self.assertIsNotNone(log.pk)
        self.assertEqual(Operation.objects.count(), 0)

    def test_finance_proposal_does_not_grant_employee_approval(self):
        op = self.submit('expense')
        with self.assertRaises(PermissionDenied):
            review_operation(op, self.employee, 'approve')
        self.assertFalse(effective_operations().filter(pk=op.pk).exists())

    def test_manager_needs_finance_grant_to_approve(self):
        op = self.submit('expense')
        with self.assertRaises(PermissionDenied):
            review_operation(op, self.manager, 'approve')
        self.manager_membership.grants = ['finance']
        self.manager_membership.save()
        approved = review_operation(op, self.manager, 'approve')
        self.assertEqual(approved.status, 'approved')

    def test_trade_total_must_match_quantity_times_price(self):
        with self.assertRaises(ValidationError):
            self.submit('expense', quantity=2, unit_price=100, amount=199)

    def test_inventory_purchase_cannot_also_be_production_expense(self):
        receipt = self.approve('stock_in', quantity=10, unit_price=10000)
        with self.assertRaises(ValidationError):
            self.submit('expense', stock_source=receipt, amount=100000, production_cost=True)

    def test_source_cannot_have_two_effective_finance_entries(self):
        receipt = self.approve('stock_in', quantity=10, unit_price=10000)
        self.approve('expense', stock_source=receipt, amount=100000, production_cost=False)
        with self.assertRaises(ValidationError):
            self.submit('expense', stock_source=receipt, amount=100000, production_cost=False)

    def test_reversal_restores_count_and_keeps_original_history(self):
        original = self.approve(quantity=15)
        reverse = review_operation(self.reversal(original), self.owner, 'approve')
        self.batch.refresh_from_db()
        original.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)
        self.assertEqual(original.status, 'approved')
        self.assertEqual(reverse.correction_of_id, original.pk)
        self.assertFalse(effective_operations().filter(pk__in=[original.pk, reverse.pk]).exists())

    def test_duplicate_reversal_is_rejected(self):
        original = self.approve()
        review_operation(self.reversal(original), self.owner, 'approve')
        with self.assertRaises(ValidationError):
            self.reversal(original)

    def test_reversal_must_match_original_quantity(self):
        original = self.approve()
        with self.assertRaises(ValidationError):
            self.reversal(original, quantity=1)

    def test_consumed_issue_cannot_be_reversed(self):
        issue = self.approve('stock_out', quantity=100, batch=self.batch)
        self.feed_log(issue, 20)
        reversal = self.reversal(issue)
        with self.assertRaises(ValidationError):
            review_operation(reversal, self.owner, 'approve')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 100)

    def test_receipt_reversal_cannot_make_stock_negative(self):
        receipt = self.approve('stock_in', quantity=100, unit_price=12000)
        self.approve('stock_out', quantity=250)
        reverse = self.reversal(receipt)
        with self.assertRaises(ValidationError):
            review_operation(reverse, self.owner, 'approve')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 50)

    def test_finance_dependency_blocks_source_reversal(self):
        receipt = self.approve('stock_in', quantity=10, unit_price=10000)
        self.approve('expense', stock_source=receipt, amount=100000, production_cost=False)
        with self.assertRaises(ValidationError):
            review_operation(self.reversal(receipt), self.owner, 'approve')

    def test_nonempty_batch_cannot_close(self):
        close = self.submit('close', quantity=0)
        with self.assertRaises(ValidationError):
            review_operation(close, self.owner, 'approve')
        self.batch.refresh_from_db()
        self.assertFalse(self.batch.closed)

    def test_empty_batch_can_close_and_preserve_history(self):
        movement = self.approve('animal_out', quantity=100)
        self.approve('close', quantity=0)
        self.batch.refresh_from_db()
        self.assertTrue(self.batch.closed)
        self.assertTrue(Operation.objects.filter(pk=movement.pk).exists())

    def test_pending_movements_block_batch_close(self):
        self.approve('animal_out', quantity=100)
        self.submit('animal_in', quantity=1)
        close = self.submit('close', quantity=0)
        with self.assertRaises(ValidationError):
            review_operation(close, self.owner, 'approve')

    def test_closed_batch_rejects_new_activity(self):
        self.approve('animal_out', quantity=100)
        self.approve('close', quantity=0)
        self.batch.refresh_from_db()
        with self.assertRaises(ValidationError):
            self.submit('animal_in', quantity=1)


class ConfigurableFieldTests(FarmTestCase):
    def field(self, **values):
        data = {'farm': self.farm, 'target': 'batch', 'key': 'weight', 'label': 'Khối lượng', 'data_type': 'number'}
        data.update(values)
        return CustomField.objects.create(**data)

    def test_required_field_is_validated(self):
        self.field(required=True)
        with self.assertRaises(ValidationError):
            validate_custom_data(self.farm, 'batch', {}, self.species)

    def test_number_keeps_decimal_precision(self):
        self.field()
        result = validate_custom_data(self.farm, 'batch', {'weight': '1.235'}, self.species)
        self.assertEqual(result['weight'], '1.235')

    def test_nonfinite_numbers_are_rejected(self):
        self.field()
        for value in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_custom_data(self.farm, 'batch', {'weight': value}, self.species)

    def test_invalid_date_is_rejected(self):
        self.field(key='date', data_type='date')
        with self.assertRaises(ValidationError):
            validate_custom_data(self.farm, 'batch', {'date': '2026-02-30'}, self.species)

    def test_unknown_choice_is_rejected(self):
        self.field(key='purpose', data_type='choice', options=['thịt', 'trứng'])
        with self.assertRaises(ValidationError):
            validate_custom_data(self.farm, 'batch', {'purpose': 'unknown'}, self.species)

    def test_unconfigured_fields_are_rejected(self):
        with self.assertRaises(ValidationError):
            validate_custom_data(self.farm, 'batch', {'rogue': 'value'}, self.species)

    def test_field_for_another_species_is_not_accepted(self):
        self.field(species=self.other_species)
        with self.assertRaises(ValidationError):
            validate_custom_data(self.farm, 'batch', {'weight': '1'}, self.species)

    def test_historical_hidden_values_survive_edit(self):
        self.field(active=False)
        result = validate_custom_data(self.farm, 'batch', {}, self.species, existing={'weight': '2.5'})
        self.assertEqual(result['weight'], '2.5')

    def test_hidden_values_cannot_be_overwritten_by_forged_input(self):
        self.field(active=False)
        result = validate_custom_data(self.farm, 'batch', {'weight': '999'}, self.species, existing={'weight': '2.5'})
        self.assertEqual(result['weight'], '2.5')

    def test_default_templates_are_per_species_and_idempotent(self):
        first = create_default_fields(self.farm, self.species)
        second = create_default_fields(self.farm, self.species)
        self.assertEqual([x.pk for x in first], [x.pk for x in second])
        self.assertTrue(all(x.species_id == self.species.pk for x in first))
        self.assertTrue(any(x.data_type == 'number' for x in first))
