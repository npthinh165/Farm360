from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from farm.models import Area, Batch, Breed, Farm, FinanceCategory, InventoryItem, Membership, Operation, Species


class FarmTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user('owner', email='owner@example.test', password='Test-only-123!')
        cls.manager = User.objects.create_user('manager', email='manager@example.test', password='Test-only-123!')
        cls.employee = User.objects.create_user('employee', email='employee@example.test', password='Test-only-123!')
        cls.outsider = User.objects.create_user('outsider', email='outsider@example.test', password='Test-only-123!')
        cls.farm = Farm.objects.create(name='Trang trại kiểm thử')
        cls.other_farm = Farm.objects.create(name='Cơ sở độc lập')
        cls.area = Area.objects.create(farm=cls.farm, code='A01', name='Khu gia cầm')
        cls.child_area = Area.objects.create(farm=cls.farm, parent=cls.area, code='A01-1', name='Chuồng con')
        cls.other_area = Area.objects.create(farm=cls.farm, code='B01', name='Khu độc lập')
        cls.foreign_area = Area.objects.create(farm=cls.other_farm, code='A01', name='Khu bên ngoài')
        cls.owner_membership = Membership.objects.create(user=cls.owner, farm=cls.farm, role='owner')
        cls.manager_membership = Membership.objects.create(user=cls.manager, farm=cls.farm, role='manager', grants=['approve_livestock','approve_stock'])
        cls.employee_membership = Membership.objects.create(user=cls.employee, farm=cls.farm, role='employee')
        cls.manager_membership.areas.add(cls.area)
        cls.employee_membership.areas.add(cls.area)
        Membership.objects.create(user=cls.outsider, farm=cls.other_farm, role='owner')
        cls.species = Species.objects.create(farm=cls.farm, name='Gà', category='poultry')
        cls.other_species = Species.objects.create(farm=cls.farm, name='Dê', category='livestock')
        cls.foreign_species = Species.objects.create(farm=cls.other_farm, name='Gà', category='poultry')
        cls.breed = Breed.objects.create(farm=cls.farm, species=cls.species, name='Gà ri')
        cls.batch = Batch.objects.create(farm=cls.farm, area=cls.area, species=cls.species, breed=cls.breed, code='GA-01', name='Lứa đầu', mode='mixed', initial_quantity=100)
        cls.target = Batch.objects.create(farm=cls.farm, area=cls.child_area, species=cls.species, breed=cls.breed, code='GA-02', name='Lứa nhận', mode='mixed', initial_quantity=10)
        cls.outside_batch = Batch.objects.create(farm=cls.farm, area=cls.other_area, species=cls.species, code='GA-03', name='Ngoài phạm vi', initial_quantity=20)
        cls.foreign_batch = Batch.objects.create(farm=cls.other_farm, area=cls.foreign_area, species=cls.foreign_species, code='GA-01', name='Bên ngoài', initial_quantity=50)
        cls.item = InventoryItem.objects.create(farm=cls.farm, area=cls.area, code='CAM-01', name='Cám tăng trưởng', quantity=Decimal('200'), average_cost=Decimal('12000'))
        cls.outside_item = InventoryItem.objects.create(farm=cls.farm, area=cls.other_area, code='CAM-02', name='Kho B', quantity=100, average_cost=10000)
        cls.foreign_item = InventoryItem.objects.create(farm=cls.other_farm, area=cls.foreign_area, code='CAM-01', name='Kho ngoài', quantity=100, average_cost=10000)
        cls.expense_category = FinanceCategory.objects.create(farm=cls.farm, name='Điện nước', kind='expense')
        cls.income_category = FinanceCategory.objects.create(farm=cls.farm, name='Xuất bán', kind='income')

    def operation(self, kind='loss', user=None, **overrides):
        values = {'farm': self.farm, 'area': self.area, 'kind': kind, 'quantity': Decimal('5'), 'created_by': user or self.employee, 'description': 'Nghiệp vụ kiểm thử'}
        if kind in {'animal_in', 'animal_out', 'loss', 'transfer', 'close'}:
            values['batch'] = self.batch
        if kind in {'stock_in', 'stock_out', 'stock_count'}:
            values['item'] = self.item
        if kind in {'income', 'expense'}:
            values['amount'] = Decimal('150000')
            values['category'] = self.income_category if kind == 'income' else self.expense_category
        values.update(overrides)
        return Operation(**values)
