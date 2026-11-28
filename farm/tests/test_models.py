from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError

from farm.models import Animal, Area, AuditLog, Batch, Breed, CareLog, CustomField, Incident, Operation
from .factories import FarmTestCase


class ModelIntegrityTests(FarmTestCase):
    def test_cross_farm_area_parent_is_rejected(self):
        area = Area(farm=self.farm, code='X', name='Sai liên kết', parent=self.foreign_area)
        with self.assertRaises(ValidationError):
            area.full_clean()

    def test_area_hierarchy_cannot_cycle(self):
        self.area.parent = self.child_area
        with self.assertRaises(ValidationError):
            self.area.full_clean()

    def test_cross_farm_species_is_rejected(self):
        breed = Breed(farm=self.farm, species=self.foreign_species, name='Sai trang trại')
        with self.assertRaises(ValidationError):
            breed.full_clean()

    def test_batch_breed_must_match_species(self):
        batch = Batch(farm=self.farm, area=self.area, species=self.other_species, breed=self.breed, code='BAD', name='Sai giống')
        with self.assertRaises(ValidationError):
            batch.full_clean()

    def test_livestock_count_is_integer(self):
        batch = Batch(farm=self.farm, area=self.area, species=self.species, code='FRACTION', name='Sai số con', initial_quantity=Decimal('1.5'))
        with self.assertRaises(ValidationError):
            batch.full_clean()

    def test_initial_count_sets_current_once(self):
        batch = Batch.objects.create(farm=self.farm, area=self.area, species=self.species, code='NEW', name='Mới', initial_quantity=37)
        batch.refresh_from_db()
        self.assertEqual(batch.current_quantity, Decimal('37'))

    def test_batch_count_cannot_be_edited_directly(self):
        self.batch.current_quantity = Decimal('300')
        with self.assertRaises(ValidationError):
            self.batch.save()
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)

    def test_batch_area_cannot_bypass_transfer(self):
        self.batch.area = self.other_area
        with self.assertRaises(ValidationError):
            self.batch.save()

    def test_batch_close_cannot_bypass_approval(self):
        self.batch.closed = True
        with self.assertRaises(ValidationError):
            self.batch.save()

    def test_inventory_count_cannot_be_edited_directly(self):
        self.item.quantity = Decimal('999')
        with self.assertRaises(ValidationError):
            self.item.save()
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 200)

    def test_inventory_valuation_cannot_be_edited_directly(self):
        self.item.average_cost = Decimal('1')
        with self.assertRaises(ValidationError):
            self.item.save()

    def test_animal_identity_does_not_add_to_herd_count(self):
        animal = Animal(farm=self.farm, batch=self.batch, code='A-1')
        animal.full_clean()
        animal.save()
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)

    def test_animal_identities_cannot_exceed_herd_count(self):
        small = Batch.objects.create(farm=self.farm, area=self.area, species=self.species, code='SMALL', name='Một con', initial_quantity=1)
        Animal.objects.create(farm=self.farm, batch=small, code='ID-1')
        with self.assertRaises(ValidationError):
            Animal(farm=self.farm, batch=small, code='ID-2').full_clean()

    def test_animal_cannot_change_status_without_movement(self):
        animal = Animal.objects.create(farm=self.farm, batch=self.batch, code='ID-1')
        animal.status = 'dead'
        with self.assertRaises(ValidationError):
            animal.save()

    def test_custom_field_has_stable_key_and_type(self):
        field = CustomField.objects.create(farm=self.farm, key='weight', label='Khối lượng', data_type='number')
        field.data_type = 'text'
        with self.assertRaises(ValidationError):
            field.full_clean()

    def test_hidden_custom_field_does_not_delete_historical_data(self):
        field = CustomField.objects.create(farm=self.farm, key='weight', label='Khối lượng', data_type='number')
        self.batch.custom_data = {'weight': '1.25'}
        self.batch.save()
        field.active = False
        field.full_clean()
        field.save()
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.custom_data['weight'], '1.25')

    def test_choice_field_requires_options(self):
        field = CustomField(farm=self.farm, key='stage', label='Giai đoạn', data_type='choice', options=[])
        with self.assertRaises(ValidationError):
            field.full_clean()

    def test_cross_farm_operation_reference_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.operation(batch=self.foreign_batch).full_clean()

    def test_operation_area_must_match_batch(self):
        with self.assertRaises(ValidationError):
            self.operation(area=self.other_area).full_clean()

    def test_animal_movement_rejects_fractional_quantity(self):
        with self.assertRaises(ValidationError):
            self.operation(quantity=Decimal('1.25')).full_clean()

    def test_finance_category_must_match_transaction_direction(self):
        with self.assertRaises(ValidationError):
            self.operation('income', category=self.expense_category).full_clean()

    def test_confirmed_operation_is_immutable(self):
        op = self.operation(status=Operation.Status.APPROVED)
        op.save()
        op.description = 'Thay đổi không có dấu vết'
        with self.assertRaises(ValidationError):
            op.save()

    def test_operation_cannot_be_deleted(self):
        op = self.operation()
        op.save()
        with self.assertRaises(ValidationError):
            op.delete()

    def test_referenced_catalogue_is_protected(self):
        with self.assertRaises(ProtectedError):
            self.species.delete()

    def test_audit_log_is_immutable(self):
        audit = AuditLog.objects.create(farm=self.farm, actor=self.owner, action='create', object_type='Batch', object_id=str(self.batch.pk))
        audit.action = 'hide'
        with self.assertRaises(ValidationError):
            audit.save()
        with self.assertRaises(ValidationError):
            audit.delete()

    def test_incident_cannot_reference_batch_from_another_area(self):
        with self.assertRaises(ValidationError):
            Incident(farm=self.farm, area=self.other_area, batch=self.batch, title='Sự cố', description='Kiểm tra', created_by=self.employee).full_clean()

    def test_resolved_incident_requires_result(self):
        with self.assertRaises(ValidationError):
            Incident(farm=self.farm, area=self.area, title='Sự cố', description='Kiểm tra', status='resolved', created_by=self.employee).full_clean()

    def test_feed_consumption_requires_issue_reference(self):
        with self.assertRaises(ValidationError):
            CareLog(farm=self.farm, batch=self.batch, note='Cho ăn', quantity=1, created_by=self.employee).full_clean()
