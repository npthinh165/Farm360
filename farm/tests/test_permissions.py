from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied

from farm.models import Batch, Membership
from farm.permissions import area_ids, assert_scope, can, membership_for, scope
from .factories import FarmTestCase


class ScopeAndRoleTests(FarmTestCase):
    def test_anonymous_has_no_membership(self):
        with self.assertRaises(PermissionDenied):
            membership_for(AnonymousUser(), self.farm)

    def test_other_farm_owner_has_no_access_here(self):
        with self.assertRaises(PermissionDenied):
            membership_for(self.outsider, self.farm)

    def test_inactive_membership_is_rejected(self):
        self.employee_membership.active = False
        self.employee_membership.save()
        with self.assertRaises(PermissionDenied):
            membership_for(self.employee, self.farm)

    def test_inactive_account_is_rejected(self):
        self.employee.is_active = False
        with self.assertRaises(PermissionDenied):
            membership_for(self.employee, self.farm)

    def test_parent_assignment_includes_descendants(self):
        self.assertIn(self.child_area.pk, area_ids(self.employee_membership))

    def test_parent_assignment_does_not_include_sibling(self):
        self.assertNotIn(self.other_area.pk, area_ids(self.employee_membership))

    def test_cross_farm_assignment_does_not_open_access(self):
        self.employee_membership.areas.add(self.foreign_area)
        self.assertNotIn(self.foreign_area.pk, area_ids(self.employee_membership))

    def test_owner_scope_is_still_one_farm(self):
        batches = scope(Batch.objects.all(), self.owner_membership)
        self.assertIn(self.outside_batch, batches)
        self.assertNotIn(self.foreign_batch, batches)

    def test_employee_scope_hides_other_area(self):
        batches = scope(Batch.objects.all(), self.employee_membership)
        self.assertIn(self.batch, batches)
        self.assertIn(self.target, batches)
        self.assertNotIn(self.outside_batch, batches)

    def test_direct_foreign_area_id_is_forbidden(self):
        with self.assertRaises(PermissionDenied):
            assert_scope(self.owner_membership, self.foreign_area)

    def test_direct_unassigned_area_id_is_forbidden(self):
        with self.assertRaises(PermissionDenied):
            assert_scope(self.employee_membership, self.other_area)

    def test_manager_finance_is_opt_in(self):
        self.assertFalse(can(self.manager_membership, 'finance'))
        self.manager_membership.grants = ['finance']
        self.assertTrue(can(self.manager_membership, 'finance'))

    def test_employee_financial_proposal_is_not_finance_read(self):
        self.assertTrue(can(self.employee_membership, 'submit'))
        self.employee_membership.grants = ['finance']
        self.assertFalse(can(self.employee_membership, 'finance'))

    def test_manager_adjustment_and_batch_close_need_delegation(self):
        for permission in ('stock_adjust', 'close_batch', 'configure'):
            with self.subTest(permission=permission):
                self.assertFalse(can(self.manager_membership, permission))

    def test_employee_cannot_approve_by_default(self):
        self.assertFalse(can(self.employee_membership, 'approve_livestock'))
        self.assertFalse(can(self.employee_membership, 'approve_stock'))

    def test_revoked_access_takes_effect_on_next_lookup(self):
        Membership.objects.filter(pk=self.employee_membership.pk).update(active=False)
        with self.assertRaises(PermissionDenied):
            membership_for(self.employee, self.farm)

    def test_role_changes_by_farm(self):
        other = Membership.objects.create(user=self.manager, farm=self.other_farm, role='employee')
        other.areas.add(self.foreign_area)
        self.assertTrue(can(membership_for(self.manager, self.farm), 'approve_livestock'))
        self.assertFalse(can(membership_for(self.manager, self.other_farm), 'approve_livestock'))
