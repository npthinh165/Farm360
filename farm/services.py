"""Transactional business rules. Only approval changes official balances."""
import json
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import Animal, AuditLog, Batch, CareLog, CustomField, InventoryItem, Operation, FinanceCategory
from .permissions import assert_scope, can, membership_for, require


ZERO = Decimal("0")
CENT = Decimal("0.01")
LIVESTOCK_KINDS = {"animal_in", "animal_out", "loss", "transfer", "close"}
STOCK_KINDS = {"stock_in", "stock_out", "stock_count"}
FINANCE_KINDS = {"income", "expense"}
EDITABLE_STATUSES = {"draft", "needs_info"}


def snapshot(obj):
    """JSON-safe audit snapshot without authentication secrets or file bytes."""
    values = {}
    for field in obj._meta.concrete_fields:
        if field.name not in {"password", "token", "secret"}:
            value = getattr(obj, field.attname)
            values[field.attname] = value
            if hasattr(value, "name") and hasattr(value, "storage"):
                values[field.attname] = value.name
    if obj.pk:
        for field in obj._meta.many_to_many:
            values[field.name] = list(getattr(obj, field.name).values_list("pk", flat=True))
    return json.loads(json.dumps(values, cls=DjangoJSONEncoder))


def audit(farm, actor, action, obj, before=None, after=None):
    return AuditLog.objects.create(
        farm=farm, actor=actor, action=action,
        object_type=obj._meta.model_name, object_id=str(obj.pk),
        before=before or {}, after=snapshot(obj) if after is None else after,
    )


def effective_operations(queryset=None):
    """Official originals that have not been reversed; reversal rows are history."""
    queryset = queryset if queryset is not None else Operation.objects.all()
    return queryset.filter(status="approved", correction_of__isnull=True).exclude(corrections__status="approved")


def validate_custom_data(farm, target, data, species=None, existing=None):
    """Validate active field definitions and retain historical, hidden values."""
    if not isinstance(data, dict):
        raise ValidationError("Thông tin bổ sung phải là một đối tượng dữ liệu.")
    result = dict(existing or {})
    definitions = CustomField.objects.filter(farm=farm, target=target, active=True)
    definitions = definitions.filter(Q(species__isnull=True) | Q(species=species)) if species else definitions.filter(species__isnull=True)
    definitions = list(definitions)
    allowed = {field.key for field in definitions}
    if set(data) - allowed - set(result):
        raise ValidationError("Có trường thông tin chưa được cấu hình cho mô hình này.")
    for field in definitions:
        value = data.get(field.key, result.get(field.key, ""))
        if value in (None, ""):
            if field.required:
                raise ValidationError(f"{field.label}: đây là trường bắt buộc.")
            result[field.key] = ""
            continue
        try:
            if field.data_type == "number":
                number = Decimal(str(value))
                if not number.is_finite():
                    raise ValueError
                result[field.key] = str(number)
            elif field.data_type == "date":
                result[field.key] = date.fromisoformat(str(value)).isoformat()
            elif field.data_type == "choice":
                if str(value) not in field.options:
                    raise ValueError
                result[field.key] = str(value)
            else:
                if not isinstance(value, (str, int, float)) or len(str(value)) > 2000:
                    raise ValueError
                result[field.key] = str(value)
        except (ValueError, TypeError, InvalidOperation):
            raise ValidationError(f"{field.label}: giá trị không đúng kiểu dữ liệu hoặc lựa chọn đã cấu hình.")
    return result


def _permission_for(op):
    if op.kind in FINANCE_KINDS:
        return "finance"
    if op.kind == "close":
        return "close_batch"
    if op.kind == "stock_count":
        return "stock_adjust"
    if op.kind in STOCK_KINDS:
        return "approve_stock"
    return "approve_livestock"


def _check_scope(op, member):
    assert_scope(member, op.area)
    if op.batch_id:
        assert_scope(member, op.batch.area)
    if op.target_area_id:
        assert_scope(member, op.target_area)
    if op.target_batch_id:
        assert_scope(member, op.target_batch.area)
    if op.item_id:
        assert_scope(member, op.item.area)
    if op.stock_source_id:
        assert_scope(member, op.stock_source.area)
    if op.correction_of_id:
        assert_scope(member, op.correction_of.area)


def _validate_relations(op):
    op.full_clean()
    if op.task_id:
        if op.task.farm_id != op.farm_id or op.task.batch_id != op.batch_id or op.kind != 'stock_out' or not op.care_kind:
            raise ValidationError('Công việc phải thuộc đúng đàn và nghiệp vụ chăm sóc.')
    if not op.area.active:
        raise ValidationError("Khu vực đã ngừng sử dụng.")
    if op.correction_of_id:
        original = op.correction_of
        if hasattr(original,'payroll_payment'): raise ValidationError('Không đảo độc lập khoản chi đã liên kết bảng lương.')
        matching = ("farm_id", "area_id", "kind", "batch_id", "target_batch_id", "animal_id", "item_id", "category_id", "quantity", "unit_price", "amount", "receipt_total", "stock_source_id", "production_cost", "billing_quantity", "sale_method", "unit", "target_area_id", "estimated", "task_id")
        if any(getattr(op, name) != getattr(original, name) for name in matching):
            raise ValidationError("Phiếu đảo phải giữ nguyên đối tượng, số lượng và giá trị của giao dịch gốc. Sau khi đảo, tạo giao dịch đúng mới.")
        if original.corrections.filter(status="approved").exists():
            raise ValidationError("Giao dịch gốc đã được điều chỉnh.")
        return
    if op.care_at and (not op.care_kind or timezone.localtime(op.care_at).date()!=op.date):
        raise ValidationError('Thời điểm chăm sóc không khớp ngày phát sinh.')
    if op.care_kind and (op.kind != 'stock_out' or not op.batch_id or op.care_kind not in ('feeding','medicine')):
        raise ValidationError('Hoạt động chăm sóc phải gắn với phiếu xuất kho và đàn nuôi.')
    if op.care_kind and op.item_id:
        categories = {'feeding':{'feed'},'medicine':{'medicine','vaccine'}}
        if op.item.category not in categories[op.care_kind]:
            raise ValidationError('Chọn đúng nhóm vật tư cho hoạt động chăm sóc.')
    if op.batch_id and op.batch.closed:
        raise ValidationError("Lứa nuôi đã kết thúc; không thể ghi nhận nghiệp vụ mới.")
    if op.target_batch_id:
        if op.kind != "transfer":
            raise ValidationError("Chỉ giao dịch chuyển khu được chọn đàn đích.")
        if op.target_batch.closed or not op.target_batch.area.active:
            raise ValidationError("Đàn hoặc khu tiếp nhận đã ngừng sử dụng.")
        if op.batch.breed_id != op.target_batch.breed_id:
            raise ValidationError("Đàn nguồn và đàn đích phải cùng giống.")
        if op.animal_id and op.target_batch.mode == "herd" and op.batch.mode != "herd":
            raise ValidationError("Đàn đích cần quản lý cá thể hoặc kết hợp để nhận cá thể.")
    if op.item_id:
        if op.kind not in STOCK_KINDS:
            raise ValidationError("Chỉ giao dịch kho được chọn vật tư; khoản thu chi liên kết bằng giao dịch nguồn.")
        if not op.item.active:
            raise ValidationError("Vật tư đã ngừng sử dụng.")
    if op.category_id and (op.kind not in FINANCE_KINDS or not op.category.active):
        raise ValidationError("Danh mục thu chi không hợp lệ hoặc đã ngừng sử dụng.")
    if op.animal_id:
        if op.kind not in {"animal_out", "loss", "transfer"} or op.animal.batch_id != op.batch_id or op.animal.status != "active":
            raise ValidationError("Cá thể phải đang nuôi trong đàn nguồn; hồ sơ cá thể không tự làm tăng số lượng đàn.")
    if op.stock_source_id:
        source = op.stock_source
        if op.kind not in FINANCE_KINDS or source.status != "approved" or source.correction_of_id or source.corrections.filter(status="approved").exists():
            raise ValidationError("Giao dịch nguồn phải đã xác nhận và còn hiệu lực.")
        if (op.kind == "expense" and source.kind not in {"stock_in", "animal_in"}) or (op.kind == "income" and source.kind != "animal_out"):
            raise ValidationError("Khoản thu liên kết xuất đàn; khoản chi liên kết nhập kho hoặc nhập đàn.")
        if source.kind == "stock_in" and op.production_cost:
            raise ValidationError("Mua vật tư chỉ ghi dòng tiền. Chi phí sản xuất được tính từ lượng thực tế sử dụng.")
        if op.amount != source.amount:
            raise ValidationError("Số tiền phải khớp giá trị giao dịch nguồn.")
        if source.batch_id and source.batch_id != op.batch_id:
            raise ValidationError("Khoản thu / chi phải liên kết cùng đàn với giao dịch nguồn.")
        if effective_operations(source.financial_entries.all()).exclude(pk=op.pk).exists():
            raise ValidationError("Giao dịch nguồn đã có khoản thu / chi xác nhận; không thể ghi nhận trùng.")
    if op.kind in FINANCE_KINDS and op.quantity and op.unit_price:
        if op.amount != (op.quantity * op.unit_price).quantize(CENT, rounding=ROUND_HALF_UP):
            raise ValidationError("Thành tiền phải bằng số lượng nhân đơn giá.")


def _normalize_numbers(op):
    for field in ("quantity", "unit_price", "amount"):
        try:
            value = Decimal(str(getattr(op, field)))
            if not value.is_finite() or value < 0:
                raise ValueError
            setattr(op, field, value)
        except (ValueError, TypeError, InvalidOperation):
            raise ValidationError({field: "Hãy nhập một số hữu hạn không âm."})


@transaction.atomic
def submit_operation(op, user, submit=True):
    member = membership_for(user, op.farm)
    require(member, "submit")
    _normalize_numbers(op)
    if op.kind in {"stock_in", "animal_in", "animal_out"} and not op.correction_of_id and not (op.kind == "animal_out" and op.sale_method == "fixed"):
        op.amount = op.receipt_total if op.kind=="stock_in" and op.receipt_total is not None else ((op.billing_quantity if op.kind=="animal_out" and op.billing_quantity is not None else op.quantity) * op.unit_price).quantize(CENT, rounding=ROUND_HALF_UP)
    repeated_fields = ("area_id", "batch_id", "target_batch_id", "animal_id", "item_id", "category_id", "kind", "quantity", "unit_price", "amount", "receipt_total", "description", "correction_of_id", "stock_source_id", "date", "counterparty", "reference", "production_cost", "lot", "expires_on", "goods", "auto_finance", "care_kind", "care_data", "care_at", "billing_quantity", "sale_method", "unit", "estimated", "target_area_id", "task_id")
    if op.pk:
        current = Operation.objects.select_for_update().get(pk=op.pk, farm=op.farm)
        if current.created_by_id != user.pk and member.role != "owner":
            raise PermissionDenied("Chỉ người tạo hoặc chủ trang trại được sửa phiếu chưa xác nhận.")
        if submit and current.status == "pending" and all(getattr(current, key) == getattr(op, key) for key in repeated_fields):
            _check_scope(current, member)
            return current
        if current.status not in EDITABLE_STATUSES:
            raise ValidationError("Chỉ chỉnh sửa bản nháp hoặc phiếu yêu cầu bổ sung.")
        before = snapshot(current)
        op.created_by = current.created_by
        op.idempotency_key = current.idempotency_key
    else:
        existing = Operation.objects.select_for_update().filter(idempotency_key=op.idempotency_key).first()
        if existing:
            if existing.farm_id != op.farm_id or existing.created_by_id != user.pk:
                raise PermissionDenied("Mã gửi phiếu không hợp lệ.")
            compare = set(repeated_fields)
            # These fields are computed from the locked ledger at approval, not submitted by the user.
            if existing.status=='approved' and op.kind in {'stock_out','stock_count'}:
                compare -= {'unit_price','amount'}
            if existing.status=='approved' and op.kind=='transfer' and op.target_area_id and not op.target_batch_id:
                compare.discard('target_batch_id')
            if any(getattr(existing, key) != getattr(op, key) for key in compare):
                raise ValidationError("Mã gửi phiếu đã được sử dụng cho nội dung khác.")
            _check_scope(existing, member)
            return existing
        before = {}
        op.created_by = user
    _check_scope(op, member)
    if op.task_id and not op.correction_of_id:
        from .tasks import visible_tasks
        if not visible_tasks(member).filter(pk=op.task_id, completed_at__isnull=True).exists():
            raise PermissionDenied('Bạn không được ghi công việc này.')
    if op.care_kind and not op.correction_of_id:
        require(member,"care")
        if not op.correction_of_id and op.batch_id:
            op.care_data=validate_custom_data(op.farm,'care',op.care_data,op.batch.species)
    op.status = "pending" if submit else "draft"
    op.approved_by = None
    op.approved_at = None
    op.effects = {}
    if op.kind == "stock_count" and op.item_id and not op.correction_of_id:
        if not op.pk or op.expected_quantity is None or (op.pk and (current.quantity!=op.quantity or current.item_id!=op.item_id)):
            op.expected_quantity = InventoryItem.objects.select_for_update().get(pk=op.item_id).quantity
    _validate_relations(op)
    op.save()
    audit(op.farm, user, "operation.submit" if submit else "operation.draft", op, before)
    return op


def _save_balance(record, fields):
    record._ledger_write = True
    record.save(update_fields=fields)


def _apply_batch_deltas(deltas, reversing_close=False):
    for batch_id in sorted(deltas, key=int):
        batch = Batch.objects.select_for_update().get(pk=int(batch_id))
        if batch.closed and not reversing_close:
            raise ValidationError("Không thể thay đổi số lượng của lứa đã kết thúc.")
        resulting = batch.current_quantity + Decimal(str(deltas[batch_id]))
        if resulting < 0:
            raise ValidationError("Số lượng vượt quá số vật nuôi hiện có trong đàn.")
        if batch.mode != "herd" and batch.animals.filter(status="active").count() > resulting:
            raise ValidationError("Biến động để lại ít vật nuôi hơn số hồ sơ cá thể đang nuôi. Hãy chọn cá thể cần xuất, hao hụt hoặc chuyển.")
        batch.current_quantity = resulting
        _save_balance(batch, ["current_quantity"])


def _apply_stock_effect(item, quantity_delta, value_delta):
    resulting = item.quantity + quantity_delta
    total_value = item.quantity * item.average_cost + value_delta
    if resulting < 0:
        raise ValidationError("Số lượng xuất / đảo giao dịch vượt quá tồn kho hiện tại.")
    if resulting and total_value < -CENT:
        raise ValidationError("Giá trị vật tư còn lại không đủ để đảo giao dịch.")
    item.quantity = resulting
    item.average_cost = max(ZERO, (total_value / resulting).quantize(CENT, rounding=ROUND_HALF_UP)) if resulting else ZERO
    _save_balance(item, ["quantity", "average_cost"])


def _approve_original(op):
    effects = {"batches": {}, "inventory": {}, "animals": {}}
    if op.kind in LIVESTOCK_KINDS:
        if op.kind == 'transfer' and not op.target_batch_id and op.target_area_id:
            from .inline_catalog import next_code
            source = Batch.objects.select_for_update().get(pk=op.batch_id)
            if not op.target_area.active:
                raise ValidationError('Nơi đến đã ngừng sử dụng.')
            target = Batch(farm=op.farm, area=op.target_area, species=source.species, breed=source.breed,
                name=source.name + ' · ' + op.target_area.name, code=next_code(Batch,op.farm,source.name),
                initial_quantity=0,start_date=op.date)
            target.name=target.name[:160]; target.full_clean(); target.save()
            op.target_batch=target
        batch_ids = sorted({op.batch_id} | ({op.target_batch_id} if op.target_batch_id else set()))
        locked = {b.pk: b for b in Batch.objects.select_for_update().filter(pk__in=batch_ids).order_by("pk")}
        batch = locked[op.batch_id]
        if batch.closed or (op.target_batch_id and locked[op.target_batch_id].closed):
            raise ValidationError("Lứa nguồn hoặc lứa đích đã kết thúc.")
        if op.kind == "close":
            if batch.current_quantity != 0:
                raise ValidationError("Chỉ kết thúc lứa khi số lượng còn lại bằng 0.")
            if Operation.objects.filter(Q(batch=batch) | Q(target_batch=batch), status="pending").exclude(pk=op.pk).exists():
                raise ValidationError("Hãy xử lý các phiếu đang chờ của lứa trước khi kết thúc.")
            batch.closed = True
            _save_balance(batch, ["closed"])
            effects["closed"] = {str(batch.pk): True}
        else:
            delta = op.quantity if op.kind == "animal_in" else -op.quantity
            effects["batches"][str(batch.pk)] = str(delta)
            if op.kind == "transfer":
                effects["batches"][str(op.target_batch_id)] = str(op.quantity)
            if op.animal_id:
                animal = Animal.objects.select_for_update().get(pk=op.animal_id)
                if animal.status != "active" or animal.batch_id != batch.pk:
                    raise ValidationError("Cá thể đã thay đổi tình trạng hoặc được chuyển đàn.")
                before = {"status": animal.status, "batch_id": animal.batch_id}
                if op.kind == "transfer":
                    animal.batch_id = op.target_batch_id
                else:
                    animal.status = "dead" if op.kind == "loss" else "sold"
                _save_balance(animal, ["status", "batch"])
                effects["animals"][str(animal.pk)] = {"before": before, "after": {"status": animal.status, "batch_id": animal.batch_id}}
            _apply_batch_deltas(effects["batches"])
    elif op.kind in STOCK_KINDS:
        item = InventoryItem.objects.select_for_update().get(pk=op.item_id)
        if op.kind == "stock_in":
            delta = op.quantity
            value = op.amount
        elif op.kind == "stock_out":
            delta = -op.quantity
            op.unit_price = item.average_cost
            op.amount = (op.quantity * item.average_cost).quantize(CENT, rounding=ROUND_HALF_UP)
            value = -op.quantity * item.average_cost
        else:
            if op.expected_quantity is None or item.quantity != op.expected_quantity:
                raise ValidationError("Tồn kho đã thay đổi sau khi kiểm đếm. Hãy hủy phiếu này và kiểm kê lại.")
            delta = op.quantity - item.quantity
            op.unit_price = item.average_cost
            value = delta * item.average_cost
            op.amount = abs(value).quantize(CENT, rounding=ROUND_HALF_UP)
        _apply_stock_effect(item, delta, value)
        effects["inventory"][str(item.pk)] = {"quantity": str(delta), "value": str(value)}
    elif op.kind in FINANCE_KINDS:
        effects["finance"] = str(op.amount if op.kind == "income" else -op.amount)
    return effects


def _approve_reversal(op):
    original = Operation.objects.select_for_update().get(pk=op.correction_of_id)
    if original.corrections.filter(status="approved").exists():
        raise ValidationError("Giao dịch đã có phiếu điều chỉnh được xác nhận.")
    if original.care_logs.exists():
        raise ValidationError("Vật tư đã có nhật ký sử dụng. Hãy đối chiếu / điều chỉnh nhật ký trước khi đảo phiếu xuất.")
    if original.financial_entries.filter(correction_of__isnull=True, status__in=["pending", "approved"]).exclude(corrections__status="approved").exists():
        raise ValidationError("Hãy điều chỉnh hoặc hủy khoản thu / chi liên kết trước khi đảo giao dịch nguồn.")
    effects = {"batches": {}, "inventory": {}, "animals": {}, "reverses": original.pk}
    for animal_id, change in original.effects.get("animals", {}).items():
        animal = Animal.objects.select_for_update().get(pk=int(animal_id))
        if animal.status != change["after"]["status"] or animal.batch_id != change["after"]["batch_id"]:
            raise ValidationError("Cá thể đã có biến động tiếp theo; phải đối chiếu các biến động sau trước.")
        animal.status = change["before"]["status"]
        animal.batch_id = change["before"]["batch_id"]
        _save_balance(animal, ["status", "batch"])
        effects["animals"][animal_id] = {"before": change["after"], "after": change["before"]}
    for batch_id in original.effects.get("closed", {}):
        batch = Batch.objects.select_for_update().get(pk=int(batch_id))
        if not batch.closed:
            raise ValidationError("Trạng thái lứa không còn khớp giao dịch kết thúc.")
        batch.closed = False
        _save_balance(batch, ["closed"])
        effects["closed"] = {batch_id: False}
    effects["batches"] = {key: str(-Decimal(value)) for key, value in original.effects.get("batches", {}).items()}
    _apply_batch_deltas(effects["batches"])
    for item_id, change in original.effects.get("inventory", {}).items():
        item = InventoryItem.objects.select_for_update().get(pk=int(item_id))
        delta, value = -Decimal(change["quantity"]), -Decimal(change["value"])
        _apply_stock_effect(item, delta, value)
        effects["inventory"][item_id] = {"quantity": str(delta), "value": str(value)}
    if "finance" in original.effects:
        effects["finance"] = str(-Decimal(original.effects["finance"]))
    return effects


def _create_linked_records(op, user):
    if op.correction_of_id:
        return
    if op.auto_finance and op.kind in {'stock_in','animal_out'} and op.amount > 0:
        kind = 'expense' if op.kind == 'stock_in' else 'income'
        name = 'Mua vật tư' if kind == 'expense' else 'Xuất bán vật nuôi'
        category = FinanceCategory.objects.filter(farm=op.farm,kind=kind,name=name,active=True).first()
        # An inactive/deleted default must not be silently reactivated. Category is optional in the ledger.
        if not category:
            category=FinanceCategory.objects.filter(farm=op.farm,kind=kind,active=True).first()
        bill = op.billing_quantity if op.kind=='animal_out' and op.billing_quantity is not None else op.quantity
        exact = (bill*op.unit_price).quantize(CENT,rounding=ROUND_HALF_UP)==op.amount
        linked=Operation(farm=op.farm,area=op.area,batch=op.batch,kind=kind,category=category,
            quantity=Decimal(1) if op.kind=='animal_out' and op.sale_method=='fixed' else bill if exact else ZERO, unit=op.unit or (op.item.unit if op.item_id else 'con'),
            unit_price=op.unit_price if exact else ZERO,amount=op.amount,date=op.date,
            description=f'Tự động từ {op.get_kind_display().lower()} · {op.description}',stock_source=op,
            counterparty=op.counterparty,goods=op.goods,reference=op.reference,
            production_cost=(kind=='income'),created_by=op.created_by,approved_by=user,
            approved_at=timezone.now(),status='approved')
        _validate_relations(linked)
        linked.effects=_approve_original(linked)
        linked.save(); audit(op.farm,user,'operation.auto_finance',linked)
    if op.kind=='stock_out' and op.care_kind:
        # Stock has already been debited by the source operation; this log never debits it again.
        log=CareLog(farm=op.farm,batch=op.batch,date=op.care_at or timezone.make_aware(
            datetime.combine(op.date, timezone.localtime().time() if op.date==timezone.localdate() else time(12))),
            kind=op.care_kind,note=op.description,stock_issue=op,quantity=op.quantity,created_by=op.created_by,task=op.task)
        log.custom_data=validate_custom_data(op.farm,'care',op.care_data,op.batch.species)
        log.full_clean(); log.save(); audit(op.farm,user,'care.auto_create',log)


@transaction.atomic
def review_operation(op, user, action, note=""):
    op = Operation.objects.select_for_update(of=("self",)).select_related("farm", "area", "batch", "target_batch", "item", "animal", "category", "stock_source", "correction_of").get(pk=op.pk)
    member = membership_for(user, op.farm)
    _check_scope(op, member)
    before = snapshot(op)
    if action in {"submit", "cancel"}:
        if op.created_by_id != user.pk and member.role != "owner":
            raise PermissionDenied("Chỉ người tạo hoặc chủ trang trại được gửi / hủy phiếu.")
        if action == "submit":
            if op.status not in EDITABLE_STATUSES:
                raise ValidationError("Phiếu không còn ở trạng thái có thể gửi xác nhận.")
            return submit_operation(op, user)
        if op.status not in {"draft", "pending", "needs_info"}:
            raise ValidationError("Không thể hủy phiếu ở trạng thái này. Phiếu đã xác nhận cần nghiệp vụ điều chỉnh.")
        op.status = "cancelled"
    else:
        require(member, _permission_for(op))
        if action not in {"approve", "reject", "needs_info"}:
            raise ValidationError("Thao tác kiểm tra không hợp lệ.")
        if action == "approve" and op.status == "approved":
            return op
        if op.status != "pending" and not (action == 'approve' and op.status in EDITABLE_STATUSES):
            raise ValidationError("Phiếu không ở trạng thái có thể duyệt.")
        if action == 'approve' and op.kind == 'stock_count' and op.expected_quantity is None:
            op.expected_quantity = InventoryItem.objects.select_for_update().get(pk=op.item_id).quantity
        if action in {"reject", "needs_info"} and not note.strip():
            raise ValidationError("Hãy nêu lý do từ chối hoặc nội dung cần bổ sung.")
        if action == "approve":
            if op.stock_source_id:
                op.stock_source = Operation.objects.select_for_update().get(pk=op.stock_source_id)
            _validate_relations(op)
            op.effects = _approve_reversal(op) if op.correction_of_id else _approve_original(op)
            op.status = "approved"
            op.approved_by = user
            op.approved_at = timezone.now()
        else:
            op.status = "rejected" if action == "reject" else "needs_info"
    op.review_note = note.strip()
    op.full_clean()
    op.save()
    audit(op.farm, user, f"operation.{action}", op, before)
    if action == "approve": _create_linked_records(op,user)
    return op


@transaction.atomic
def save_care(log, user):
    member = membership_for(user, log.farm)
    require(member, "care")
    batch = Batch.objects.select_for_update().get(pk=log.batch_id)
    assert_scope(member, batch.area)
    if batch.farm_id != log.farm_id:
        raise ValidationError("Đàn không thuộc trang trại này.")
    if batch.closed:
        raise ValidationError("Lứa nuôi đã kết thúc; không ghi thêm nhật ký.")
    before = {}
    existing = None
    if log.pk:
        existing = CareLog.objects.select_for_update().get(pk=log.pk, farm=log.farm)
        assert_scope(member, existing.batch.area)
        if member.role == "employee" and existing.created_by_id != user.pk:
            raise PermissionDenied("Bạn chỉ được sửa nhật ký do mình tạo.")
        before = snapshot(existing)
        log.created_by = existing.created_by
    else:
        log.created_by = user
    log.custom_data = validate_custom_data(log.farm, "care", log.custom_data, batch.species, existing.custom_data if existing else None)
    if log.task_id and not (existing and existing.task_id==log.task_id and existing.batch_id==log.batch_id):
        from .tasks import visible_tasks
        if not visible_tasks(member).filter(pk=log.task_id,batch=batch,completed_at__isnull=True).exists():
            raise PermissionDenied('Công việc không thuộc đàn hoặc phạm vi được giao.')
    log.full_clean()
    if log.stock_issue_id:
        issue = Operation.objects.select_for_update().get(pk=log.stock_issue_id)
        if issue.farm_id != log.farm_id or issue.batch_id != log.batch_id or issue.kind != "stock_out" or issue.status != "approved" or issue.correction_of_id or issue.corrections.filter(status="approved").exists():
            raise ValidationError("Hãy chọn phiếu xuất kho đã xác nhận còn hiệu lực của đúng đàn.")
        if log.quantity <= 0:
            raise ValidationError("Lượng sử dụng phải lớn hơn 0 khi liên kết phiếu xuất kho.")
        if timezone.localtime(log.date).date() < issue.date:
            raise ValidationError("Thời gian sử dụng không được trước ngày cấp phát.")
        consumed = issue.care_logs.exclude(pk=log.pk).aggregate(total=Sum("quantity"))["total"] or ZERO
        if consumed + log.quantity > issue.quantity:
            raise ValidationError("Tổng lượng thực tế sử dụng vượt lượng đã cấp phát trong phiếu xuất kho.")
    elif log.kind in {"feeding", "medicine"}:
        raise ValidationError("Nhật ký cho ăn / dùng thuốc cần liên kết phiếu cấp phát đã xác nhận.")
    log.save()
    audit(log.farm, user, "care.update" if before else "care.create", log, before)
    return log


def create_default_fields(farm, species):
    """Optional starting templates; owner can relabel or hide all suggestions."""
    templates = {
        "poultry": [("purpose", "Mục đích nuôi", "text", ""), ("starting_age", "Tuổi lúc nhập", "number", "ngày")],
        "livestock": [("purpose", "Mục đích nuôi", "text", ""), ("starting_weight", "Khối lượng lúc nhập", "number", "kg")],
        "aquatic": [("purpose", "Mục đích nuôi", "text", ""), ("stocking_density", "Mật độ thả", "number", "con/m²"), ("count_method", "Phương pháp kiểm đếm / ước tính", "text", "")],
    }
    created = []
    for key, label, data_type, unit in templates.get(species.category, templates["poultry"]):
        obj, _ = CustomField.objects.get_or_create(farm=farm, target="batch", key=f"{species.pk}_{key}", defaults={"species": species, "label": label, "data_type": data_type, "unit": unit})
        created.append(obj)
    return created


@transaction.atomic
def remove_operation(op, user, *, linked=False):
    """Cancel an unapplied record, or post an auditable inverse of an applied record.

    Linked automatic entries are reversed in the same transaction. The original
    ledger is never physically deleted. A paid payroll cannot be reversed here.
    """
    member=membership_for(user,op.farm)
    require(member,'delete_records')
    op=Operation.objects.select_for_update().get(pk=op.pk,farm=op.farm)
    _check_scope(op,member)
    require(member,_permission_for(op))
    if hasattr(op,'payroll_payment'):
        raise ValidationError('Khoản chi lương đã thanh toán. Không xóa riêng để tránh sai bảng lương.')
    if op.correction_of_id:
        raise ValidationError('Phiếu điều chỉnh là lịch sử đối chiếu; không xóa riêng.')
    if op.stock_source_id and op.status=='approved' and not linked:
        raise ValidationError('Khoản thu chi đã liên kết nghiệp vụ nguồn. Hãy xóa / điều chỉnh nghiệp vụ nguồn.')
    if op.status=='cancelled' or op.corrections.filter(status='approved').exists(): return
    if op.status!='approved':
        before=snapshot(op)
        # No balance has been applied; cancel even a rejected record without re-validating stale catalog values.
        Operation.objects.filter(pk=op.pk).update(status='cancelled',review_note='Đã xóa khỏi nghiệp vụ đang xử lý',updated_at=timezone.now())
        op.refresh_from_db();audit(op.farm,user,'operation.cancel',op,before)
        return
    for entry in op.financial_entries.filter(correction_of__isnull=True).exclude(status='cancelled'):
        remove_operation(entry,user,linked=True)
    for log in op.care_logs.all():
        audit(log.farm,user,'Xóa nhật ký cùng giao dịch nguồn',log,snapshot(log),{})
        task_id=log.task_id
        log.delete()
        if task_id:
            from .models import CareTask
            CareTask.objects.filter(pk=task_id,archived=False,logs__isnull=True).update(completed_at=None)
    # Build inverse from persisted values, not from current balances or a client payload.
    data={f.attname:getattr(op,f.attname) for f in op._meta.concrete_fields if f.name not in
          {'id','status','created_by','approved_by','created_at','updated_at','approved_at','idempotency_key','effects','review_note','correction_of','care_at'}}
    data.update(description='Xóa / đảo giao dịch đã ghi nhận',correction_of=op,created_by=user,date=max(op.date,timezone.localdate()))
    inverse=Operation(**data)
    inverse=submit_operation(inverse,user,submit=False)
    review_operation(inverse,user,'approve')
