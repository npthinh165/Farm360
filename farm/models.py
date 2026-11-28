"""Farm-owned records and the immutable approval ledger."""
import uuid
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


def quantity_field(**kwargs):
    return models.DecimalField(max_digits=16, decimal_places=3, default=0, validators=[MinValueValidator(0)], **kwargs)


def money_field(**kwargs):
    return models.DecimalField(max_digits=18, decimal_places=2, default=0, validators=[MinValueValidator(0)], **kwargs)


class Farm(models.Model):
    name = models.CharField("Tên trang trại", max_length=160)
    address = models.CharField("Địa chỉ", max_length=300, blank=True)
    phone = models.CharField("Điện thoại", max_length=30, blank=True)
    description = models.TextField("Mô tả", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class FarmRecord(models.Model):
    farm = models.ForeignKey(Farm, on_delete=models.PROTECT)

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        for field in self._meta.fields:
            if isinstance(field, models.ForeignKey) and field.name not in ("farm", "user", "created_by", "approved_by", "actor"):
                if getattr(self, field.attname, None):
                    related = getattr(self, field.name)
                    if getattr(related, "farm_id", self.farm_id) != self.farm_id:
                        raise ValidationError({field.name: "Dữ liệu liên kết phải thuộc cùng trang trại."})


class Membership(FarmRecord):
    class Role(models.TextChoices):
        OWNER = "owner", "Chủ trang trại"
        MANAGER = "manager", "Quản lý"
        EMPLOYEE = "employee", "Nhân viên"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships", null=True, blank=True)
    display_name = models.CharField("Họ và tên", max_length=150, blank=True)
    contact_email = models.EmailField("Email liên hệ", blank=True)
    role = models.CharField("Vai trò", max_length=12, choices=Role.choices, default=Role.EMPLOYEE)
    active = models.BooleanField("Đang hoạt động", default=True)
    areas = models.ManyToManyField("Area", blank=True, related_name="memberships")
    grants = models.JSONField(default=list, blank=True)
    job_title = models.CharField("Vị trí công việc", max_length=100, blank=True)
    phone = models.CharField("Điện thoại", max_length=30, blank=True)
    assigned_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["farm", "user"], name="unique_farm_member"), models.CheckConstraint(condition=~Q(role="owner") | Q(user__isnull=False), name="owner_requires_account")]

    def clean(self):
        super().clean()
        if not isinstance(self.grants, list) or not all(isinstance(item, str) for item in self.grants):
            raise ValidationError({"grants": "Quyền bổ sung phải là một danh sách."})

    def __str__(self):
        return self.display_name or (self.user.get_full_name() or self.user.get_username() if self.user_id else "Nhân viên chưa đặt tên")


class Area(FarmRecord):
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    code = models.CharField("Mã khu", max_length=40)
    name = models.CharField("Tên khu nuôi", max_length=160)
    kind = models.CharField("Loại khu", max_length=50, default="barn")
    active = models.BooleanField("Đang sử dụng", default=True)
    custom_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["farm", "code"], name="unique_farm_area_code")]

    def clean(self):
        super().clean()
        parent, seen = self.parent, {self.pk} if self.pk else set()
        while parent:
            if parent.pk in seen:
                raise ValidationError({"parent": "Cây khu vực không được tạo vòng lặp."})
            seen.add(parent.pk)
            parent = parent.parent

    def __str__(self):
        return self.name


class Species(FarmRecord):
    class Category(models.TextChoices):
        POULTRY = "poultry", "Gia cầm"
        LIVESTOCK = "livestock", "Gia súc"
        AQUATIC = "aquatic", "Thủy sản"
        OTHER = "other", "Khác"

    name = models.CharField("Tên loài", max_length=100)
    category = models.CharField("Nhóm vật nuôi", max_length=20, choices=Category.choices)
    unit = models.CharField("Đơn vị", max_length=30, default="con")
    active = models.BooleanField("Đang sử dụng", default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["farm", "name"], name="unique_farm_species")]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.pk and self.batches.exists() and type(self).objects.get(pk=self.pk).unit != self.unit:
            raise ValidationError({"unit": "Loài đã có dữ liệu chăn nuôi; giữ nguyên đơn vị để bảo toàn số lượng lịch sử."})


class Breed(FarmRecord):
    species = models.ForeignKey(Species, on_delete=models.PROTECT, related_name="breeds")
    name = models.CharField("Tên giống", max_length=100)
    active = models.BooleanField("Đang sử dụng", default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["species", "name"], name="unique_species_breed")]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.pk and Batch.objects.filter(breed=self).exists() and type(self).objects.get(pk=self.pk).species_id != self.species_id:
            raise ValidationError({"species": "Giống đã được sử dụng trong đàn; không thể đổi loài."})


class Batch(FarmRecord):
    class Mode(models.TextChoices):
        HERD = "herd", "Theo đàn / lứa"
        INDIVIDUAL = "individual", "Theo cá thể"
        MIXED = "mixed", "Kết hợp"

    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="batches")
    species = models.ForeignKey(Species, on_delete=models.PROTECT, related_name="batches")
    breed = models.ForeignKey(Breed, on_delete=models.PROTECT, null=True, blank=True)
    code = models.CharField("Mã đàn / lứa", max_length=40)
    name = models.CharField("Tên đàn / lứa", max_length=160)
    mode = models.CharField("Phương thức quản lý", max_length=20, choices=Mode.choices, default=Mode.HERD)
    start_date = models.DateField("Ngày bắt đầu", default=timezone.localdate)
    initial_quantity = quantity_field(verbose_name="Số lượng ban đầu")
    current_quantity = quantity_field(verbose_name="Số lượng hiện tại")
    closed = models.BooleanField("Đã kết thúc", default=False)
    archived = models.BooleanField("Đã lưu trữ",default=False,editable=False)
    custom_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-start_date", "code"]
        constraints = [
            models.UniqueConstraint(fields=["farm", "code"], name="unique_farm_batch_code"),
            models.CheckConstraint(condition=Q(current_quantity__gte=0) & Q(initial_quantity__gte=0), name="batch_nonnegative"),
        ]

    def clean(self):
        super().clean()
        if self.breed_id and self.breed.species_id != self.species_id:
            raise ValidationError({"breed": "Giống phải thuộc loài đã chọn."})
        if self.initial_quantity is not None and self.initial_quantity != int(self.initial_quantity):
            raise ValidationError({"initial_quantity": "Số lượng vật nuôi phải là số nguyên."})
        if self._state.adding:
            self.current_quantity = self.initial_quantity

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.current_quantity = self.initial_quantity
        elif not getattr(self, "_ledger_write", False):
            old = type(self).objects.get(pk=self.pk)
            if old.start_date != self.start_date:
                # Correct a mistaken starting date without moving the opening balance after recorded events.
                if (Operation.objects.filter(Q(batch=self)|Q(target_batch=self),date__lt=self.start_date).exists()
                        or self.care_logs.filter(date__date__lt=self.start_date).exists()
                        or CareTask.objects.filter(batch=self,date__lt=self.start_date).exists()
                        or Incident.objects.filter(batch=self,created_at__date__lt=self.start_date).exists()):
                    raise ValidationError({'start_date':'Ngày bắt đầu không được sau ngày có giao dịch, nhật ký hoặc công việc của đàn.'})
            if any(getattr(old, f) != getattr(self, f) for f in ("initial_quantity", "current_quantity", "closed", "area_id", "species_id")):
                raise ValidationError("Số lượng, khu nuôi, loài và trạng thái lứa chỉ thay đổi qua nghiệp vụ được xác nhận.")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Animal(FarmRecord):
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="animals")
    code = models.CharField("Mã cá thể", max_length=50)
    name = models.CharField("Tên / dấu nhận biết cá thể", max_length=150, blank=True)
    birth_date = models.DateField("Ngày sinh / ngày nhập", null=True, blank=True)
    sex = models.CharField("Giới tính", max_length=10, choices=[("male", "Đực"), ("female", "Cái"), ("unknown", "Chưa rõ")], default="unknown")
    origin = models.CharField("Nguồn gốc", max_length=250, blank=True)
    status = models.CharField("Tình trạng", max_length=15, choices=[("active", "Đang nuôi"), ("sold", "Đã xuất"), ("dead", "Đã chết")], default="active")
    custom_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["farm", "code"], name="unique_farm_animal_code")]

    def clean(self):
        super().clean()
        if self.batch_id:
            if self.batch.mode == "herd":
                raise ValidationError({"batch": "Hãy chọn phương thức theo cá thể hoặc kết hợp trước khi tạo hồ sơ cá thể."})
            if self.batch.closed:
                raise ValidationError({"batch": "Lứa nuôi đã kết thúc."})
            if self.status == "active" and Animal.objects.filter(batch_id=self.batch_id, status="active").exclude(pk=self.pk).count() + 1 > self.batch.current_quantity:
                raise ValidationError({"batch": "Số hồ sơ cá thể đang nuôi không được vượt số lượng đàn. Hãy ghi nhận nhập đàn trước."})

    def save(self, *args, **kwargs):
        if self.pk and not getattr(self, "_ledger_write", False):
            old = type(self).objects.get(pk=self.pk)
            if old.status != self.status or old.batch_id != self.batch_id:
                raise ValidationError("Hãy dùng nghiệp vụ biến động để đổi đàn hoặc tình trạng cá thể.")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name or f"Cá thể {self.pk or 'mới'}"


class CustomField(FarmRecord):
    species = models.ForeignKey(Species, on_delete=models.PROTECT, null=True, blank=True)
    target = models.CharField("Áp dụng cho", max_length=20, choices=[("batch", "Đàn / lứa"), ("animal", "Cá thể"), ("area", "Khu nuôi"), ("care", "Nhật ký chăm sóc")], default="batch")
    key = models.SlugField("Mã trường", max_length=60)
    label = models.CharField("Tên hiển thị", max_length=120)
    description = models.CharField("Mô tả", max_length=300, blank=True)
    data_type = models.CharField("Kiểu dữ liệu", max_length=20, choices=[("text", "Văn bản"), ("number", "Số"), ("date", "Ngày tháng"), ("choice", "Lựa chọn")], default="text")
    unit = models.CharField("Đơn vị", max_length=30, blank=True)
    required = models.BooleanField("Bắt buộc", default=False)
    active = models.BooleanField("Hiển thị", default=True)
    options = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["target", "label"]
        constraints = [models.UniqueConstraint(fields=["farm", "target", "key"], name="unique_custom_field_key")]

    def clean(self):
        super().clean()
        if not isinstance(self.options, list) or not all(isinstance(option, str) for option in self.options):
            raise ValidationError({"options": "Các lựa chọn phải là danh sách văn bản."})
        if self.data_type == "choice" and not self.options:
            raise ValidationError({"options": "Hãy nhập ít nhất một lựa chọn."})
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if any(getattr(old, field) != getattr(self, field) for field in ("key", "data_type", "target", "species_id")):
                raise ValidationError("Mã, kiểu dữ liệu và phạm vi trường đã tạo không đổi để bảo toàn lịch sử. Hãy ẩn trường cũ và tạo trường mới.")

    def __str__(self):
        return self.label


class InventoryItem(FarmRecord):
    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="inventory_items")
    code = models.CharField("Mã vật tư", max_length=40)
    name = models.CharField("Tên vật tư", max_length=160)
    category = models.CharField("Nhóm", max_length=30, choices=[("feed", "Thức ăn"), ("medicine", "Thuốc"), ("vaccine", "Vắc-xin"), ("supply", "Vật tư khác")], default="feed")
    unit = models.CharField("Đơn vị", max_length=30, default="kg")
    quantity = quantity_field(verbose_name="Tồn kho")
    average_cost = money_field(verbose_name="Giá bình quân")
    note = models.TextField("Ghi chú", blank=True)
    min_quantity = quantity_field(verbose_name="Tồn tối thiểu")
    active = models.BooleanField("Đang sử dụng", default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["farm", "code"], name="unique_farm_item_code"),
            models.CheckConstraint(condition=Q(quantity__gte=0) & Q(average_cost__gte=0), name="inventory_nonnegative"),
        ]

    def save(self, *args, **kwargs):
        if self.pk and not getattr(self, "_ledger_write", False):
            old = type(self).objects.get(pk=self.pk)
            if old.quantity != self.quantity or old.average_cost != self.average_cost or old.area_id != self.area_id:
                raise ValidationError("Tồn kho và giá vốn chỉ thay đổi qua giao dịch kho được xác nhận.")
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.pk and self.operations.exists() and type(self).objects.get(pk=self.pk).unit != self.unit:
            raise ValidationError({"unit": "Vật tư đã có giao dịch; giữ nguyên đơn vị để bảo toàn lịch sử kho."})

    def __str__(self):
        return self.name


class FinanceCategory(FarmRecord):
    name = models.CharField("Tên danh mục", max_length=100)
    kind = models.CharField("Loại", max_length=10, choices=[("income", "Khoản thu"), ("expense", "Khoản chi")])
    active = models.BooleanField("Đang sử dụng", default=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["farm", "kind", "name"], name="unique_finance_category")]

    def __str__(self):
        return self.name


class Operation(FarmRecord):
    class Kind(models.TextChoices):
        ANIMAL_IN = "animal_in", "Nhập đàn"
        ANIMAL_OUT = "animal_out", "Xuất đàn"
        LOSS = "loss", "Hao hụt"
        TRANSFER = "transfer", "Chuyển khu nuôi"
        CLOSE = "close", "Kết thúc lứa"
        STOCK_IN = "stock_in", "Nhập kho"
        STOCK_OUT = "stock_out", "Xuất kho"
        STOCK_COUNT = "stock_count", "Kiểm kê kho"
        INCOME = "income", "Khoản thu"
        EXPENSE = "expense", "Khoản chi"

    class Status(models.TextChoices):
        DRAFT = "draft", "Bản nháp"
        PENDING = "pending", "Cần duyệt"
        NEEDS_INFO = "needs_info", "Cần bổ sung"
        APPROVED = "approved", "Đã xác nhận"
        REJECTED = "rejected", "Từ chối"
        CANCELLED = "cancelled", "Đã hủy"

    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="operations")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True, related_name="operations")
    target_batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True, related_name="incoming_operations")
    animal = models.ForeignKey(Animal, on_delete=models.PROTECT, null=True, blank=True, related_name="operations")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, null=True, blank=True, related_name="operations")
    category = models.ForeignKey(FinanceCategory, on_delete=models.PROTECT, null=True, blank=True)
    kind = models.CharField("Nghiệp vụ", max_length=20, choices=Kind.choices)
    quantity = quantity_field(verbose_name="Số con / lượng tồn kho")
    sale_method = models.CharField("Cách tính tiền bán", max_length=12, choices=[("unit_price", "Theo số lượng và đơn giá"), ("fixed", "Bán khoán / trọn gói")], default="unit_price")
    billing_quantity = models.DecimalField("Số lượng tính tiền", max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    unit = models.CharField("Đơn vị tính tiền", max_length=30, blank=True)
    estimated = models.BooleanField("Số con ước tính", default=False)
    target_area = models.ForeignKey(Area, on_delete=models.PROTECT, null=True, blank=True, related_name="incoming_transfers", verbose_name="Chuồng / ao đến")
    task = models.ForeignKey("CareTask", on_delete=models.PROTECT, null=True, blank=True, related_name="operations", verbose_name="Công việc")
    expected_quantity = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, editable=False)
    unit_price = money_field(verbose_name="Đơn giá")
    amount = money_field(verbose_name="Số tiền")
    receipt_total = models.DecimalField("Tổng tiền nhập thực tế",max_digits=18,decimal_places=2,null=True,blank=True,validators=[MinValueValidator(0)],editable=False)
    date = models.DateField("Ngày phát sinh", default=timezone.localdate)
    description = models.TextField("Ghi chú", blank=True)
    counterparty = models.CharField("Đối tác / nguồn", max_length=200, blank=True)
    goods = models.CharField("Hàng hóa / sản phẩm", max_length=200, blank=True)
    reference = models.CharField("Mã tham chiếu", max_length=100, blank=True)
    production_cost = models.BooleanField("Tính vào chi phí sản xuất", default=True)
    auto_finance = models.BooleanField(default=False, verbose_name="Tự động ghi thu chi")
    care_kind = models.CharField(max_length=20, blank=True, default="", choices=[("feeding","Cho ăn"),("medicine","Dùng thuốc")])
    care_data = models.JSONField(default=dict, blank=True, editable=False)
    care_at = models.DateTimeField("Thời điểm chăm sóc",null=True,blank=True,editable=False)
    stock_source = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="financial_entries")
    correction_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="corrections")
    lot = models.CharField("Lô vật tư", max_length=80, blank=True)
    expires_on = models.DateField("Hạn sử dụng", null=True, blank=True)
    status = models.CharField("Trạng thái", max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="farm_operations")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="approved_farm_operations")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField("Ý kiến kiểm tra", blank=True)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    effects = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["farm", "status", "kind"]), models.Index(fields=["farm", "date"])]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=0) & Q(amount__gte=0) & Q(unit_price__gte=0), name="operation_nonnegative"),
            models.UniqueConstraint(fields=["correction_of"], condition=Q(status="approved", correction_of__isnull=False), name="one_approved_correction"),
        ]

    def clean(self):
        super().clean()
        livestock = {"animal_in", "animal_out", "loss", "transfer", "close"}
        stock = {"stock_in", "stock_out", "stock_count"}
        if self.sale_method == "fixed":
            if self.kind != "animal_out" or not self.amount or self.amount <= 0 or self.unit_price != 0 or self.billing_quantity is not None:
                raise ValidationError("Bán khoán cần tổng tiền dương, không sử dụng đơn giá hoặc lượng tính tiền.")
        if self.receipt_total is not None and self.kind != "stock_in":
            raise ValidationError("Tổng tiền nhập chỉ áp dụng cho nhập kho.")
        if self.kind in livestock and not self.batch_id:
            raise ValidationError({"batch": "Hãy chọn đàn / lứa nuôi."})
        if self.kind in stock and not self.item_id:
            raise ValidationError({"item": "Hãy chọn vật tư."})
        if self.batch_id and self.area_id != self.batch.area_id:
            raise ValidationError({"area": "Khu vực phải trùng với khu của đàn / lứa."})
        if self.date and any(batch and self.date < batch.start_date for batch in (self.batch, self.target_batch)):
            raise ValidationError({"date": "Ngày phát sinh không được trước ngày bắt đầu đàn / lứa liên quan."})
        if self.correction_of_id and self.date and self.date < self.correction_of.date:
            raise ValidationError({"date": "Ngày điều chỉnh không được trước giao dịch gốc."})
        if self.kind in stock and self.item_id and not self.batch_id and self.area_id != self.item.area_id:
            raise ValidationError({"area": "Khu vực phải trùng với khu của vật tư."})
        if self.kind in livestock - {"close"} and self.quantity is not None and self.quantity != int(self.quantity):
            raise ValidationError({"quantity": "Số lượng vật nuôi phải là số nguyên."})
        if self.kind not in {"close", "stock_count", "income", "expense"} and self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Số lượng phải lớn hơn 0."})
        if self.kind == "transfer":
            if (not self.target_batch_id and not self.target_area_id) or (self.target_batch_id and self.target_batch_id == self.batch_id):
                raise ValidationError({"target_batch": "Hãy chọn một đàn đích khác đàn nguồn."})
            if self.target_area_id and self.batch_id and self.target_area_id == self.batch.area_id:
                raise ValidationError({"target_area": "Chọn chuồng / ao khác nơi đang nuôi."})
            if self.target_area_id and self.target_batch_id and self.target_batch.area_id != self.target_area_id:
                raise ValidationError({"target_batch": "Đàn nhận phải ở đúng nơi đến."})
            if self.batch_id and self.target_batch_id and self.batch.species_id != self.target_batch.species_id:
                raise ValidationError({"target_batch": "Hai đàn phải cùng loài."})
        if self.animal_id and self.quantity != 1:
            raise ValidationError({"quantity": "Biến động một cá thể phải có số lượng là 1."})
        if self.kind in {"income", "expense"}:
            if self.amount is not None and self.amount <= 0:
                raise ValidationError({"amount": "Số tiền phải lớn hơn 0."})
            if self.category_id and self.category.kind != self.kind:
                raise ValidationError({"category": "Danh mục không đúng loại thu / chi."})
        if self.correction_of_id:
            if self.pk == self.correction_of_id or self.correction_of.correction_of_id:
                raise ValidationError({"correction_of": "Không thể đảo một phiếu điều chỉnh."})
            if self.correction_of.status != "approved" or self.correction_of.kind != self.kind:
                raise ValidationError({"correction_of": "Chỉ điều chỉnh giao dịch đã xác nhận cùng loại."})
            if not self.description.strip():
                raise ValidationError({"description": "Hãy nêu lý do điều chỉnh."})

    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.status == "approved":
                fields = [field.attname for field in self._meta.concrete_fields if field.name != "updated_at"]
                if any(getattr(old, field) != getattr(self, field) for field in fields):
                    raise ValidationError("Giao dịch đã xác nhận không được sửa. Hãy tạo phiếu điều chỉnh có lưu vết.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Giao dịch được giữ để đối chiếu. Hãy hủy bản nháp hoặc tạo phiếu điều chỉnh.")

    def __str__(self):
        return f"{self.get_kind_display()} · {self.date:%d/%m/%Y}"


class CareLog(FarmRecord):
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="care_logs")
    date = models.DateTimeField("Thời gian", default=timezone.now)
    kind = models.CharField("Hoạt động", max_length=30, choices=[("feeding", "Cho ăn"), ("cleaning", "Vệ sinh"), ("health", "Sức khỏe"), ("medicine", "Dùng thuốc"), ("environment", "Môi trường"), ("other", "Khác")], default="feeding")
    note = models.TextField("Ghi chú", blank=True)
    task = models.ForeignKey("CareTask", on_delete=models.PROTECT, null=True, blank=True, related_name="logs", verbose_name="Công việc")
    stock_issue = models.ForeignKey(Operation, on_delete=models.PROTECT, null=True, blank=True, related_name="care_logs")
    quantity = quantity_field(verbose_name="Lượng thực tế sử dụng")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    custom_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.CheckConstraint(condition=Q(quantity__gte=0), name="care_quantity_nonnegative")]

    def clean(self):
        super().clean()
        if self.quantity and not self.stock_issue_id:
            raise ValidationError({"stock_issue": "Lượng vật tư sử dụng phải liên kết phiếu xuất kho đã xác nhận."})


class Incident(FarmRecord):
    area = models.ForeignKey(Area, on_delete=models.PROTECT, related_name="incidents")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, null=True, blank=True, related_name="incidents")
    title = models.CharField("Tiêu đề", max_length=160)
    description = models.TextField("Ghi chú", blank=True)
    affected_quantity = models.DecimalField("Số con bị ảnh hưởng (ước tính)", max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    severity = models.CharField("Mức độ", max_length=15, choices=[("low", "Thấp"), ("medium", "Trung bình"), ("high", "Cao"), ("critical", "Khẩn cấp")], default="medium")
    status = models.CharField("Trạng thái", max_length=20, choices=[("open", "Mới ghi nhận"), ("in_progress", "Đang xử lý"), ("resolved", "Đã xử lý")], default="open")
    resolution = models.TextField("Kết quả xử lý", blank=True)
    image = models.FileField("Hình ảnh", upload_to="incidents/%Y/%m/", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        if self.batch_id and self.batch.area_id != self.area_id:
            raise ValidationError({"batch": "Đàn phải thuộc khu vực đã chọn."})
        if self.affected_quantity is not None and self.affected_quantity != int(self.affected_quantity):
            raise ValidationError({"affected_quantity":"Nhập số con nguyên hoặc bỏ trống."})
        if self.batch_id and self.affected_quantity is not None and self.affected_quantity > self.batch.current_quantity:
            raise ValidationError({"affected_quantity":"Số con ảnh hưởng vượt số con đang nuôi."})
        if self.status == "resolved" and not self.resolution.strip():
            raise ValidationError({"resolution": "Hãy ghi kết quả xử lý sự cố."})

    def __str__(self):
        return self.title


class AuditLog(FarmRecord):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=80)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["farm", "created_at"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Nhật ký kiểm toán không được chỉnh sửa.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Nhật ký kiểm toán không được xóa.")


class LoginAlias(models.Model):
    """Explicitly provisioned global login identifiers; contact phones are not aliases."""
    kind = models.CharField(max_length=10, choices=[('phone', 'Số điện thoại'), ('email', 'Email')])
    value = models.CharField(max_length=254)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='login_aliases')
    active = models.BooleanField(default=True)
    verified_at = models.DateTimeField(default=timezone.now)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['kind', 'value'], name='unique_login_alias')]


class StaffRecovery(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    farm = models.ForeignKey(Farm, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class AuthenticationAttempt(models.Model):
    """A bounded time window shared by every WSGI worker, storing hashed keys only."""
    key = models.CharField(max_length=64, unique=True)
    failures = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(default=timezone.now)


class AccountSecurityState(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name='security_state')
    must_change_password = models.BooleanField(default=False)


class FarmLayout(models.Model):
    """One shared, protected raster background per farm."""
    farm = models.OneToOneField(Farm, on_delete=models.CASCADE, related_name='layout')
    background = models.BinaryField(blank=True, default=bytes)
    width = models.PositiveIntegerField(default=1200)
    height = models.PositiveIntegerField(default=720)


class LayoutPin(models.Model):
    """Normalized coordinates relative to the image, not the viewport."""
    area = models.OneToOneField(Area, on_delete=models.CASCADE, related_name='layout_pin')
    x = models.FloatField(default=0.5)
    y = models.FloatField(default=0.5)
    rotation = models.PositiveSmallIntegerField(default=0)
    sex = models.CharField(max_length=12, default='auto', choices=[
        ('auto', 'Tự động'), ('male', 'Trống'), ('female', 'Mái'), ('mixed', 'Cả trống và mái')])

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(x__gte=0, x__lte=1, y__gte=0, y__lte=1, rotation__lt=360), name='layout_pin_valid_position')]


class Attendance(FarmRecord):
    class Status(models.TextChoices):
        FULL = 'full', 'Đủ công'
        HALF = 'half', 'Nửa công'
        LEAVE = 'leave', 'Nghỉ phép'
        ABSENT = 'absent', 'Nghỉ không phép'
    member = models.ForeignKey(Membership, on_delete=models.PROTECT, verbose_name='Nhân viên')
    date = models.DateField('Ngày')
    status = models.CharField('Chấm công', max_length=10, choices=Status.choices, default=Status.FULL)
    overtime = models.DecimalField('Giờ tăng ca', max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    note = models.CharField('Ghi chú', max_length=300, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['member','date'],name='one_attendance_per_day')]
        ordering = ['date','member_id']
    def clean(self):
        super().clean()
        if self.overtime is not None and self.overtime > 24:
            raise ValidationError({'overtime':'Tăng ca không vượt 24 giờ/ngày.'})
        if self.date and self.date > timezone.localdate():
            raise ValidationError({'date':'Không chấm công cho ngày trong tương lai.'})


class Payroll(FarmRecord):
    member = models.ForeignKey(Membership, on_delete=models.PROTECT, verbose_name='Nhân viên')
    month = models.DateField('Tháng lương')
    area = models.ForeignKey(Area, on_delete=models.PROTECT, verbose_name='Nơi ghi chi phí lương')
    method = models.CharField('Cách tính', max_length=10, choices=[('daily','Theo ngày công'),('monthly','Theo lương tháng')],default='daily')
    rate = money_field(verbose_name='Đơn giá ngày / lương tháng')
    standard_days = models.DecimalField('Số công chuẩn tháng',max_digits=5,decimal_places=2,default=26,validators=[MinValueValidator(1)])
    overtime_rate = money_field(verbose_name='Tiền tăng ca / giờ')
    bonus = money_field(verbose_name='Thưởng')
    allowance = money_field(verbose_name='Phụ cấp')
    advance = money_field(verbose_name='Tạm ứng')
    deduction = money_field(verbose_name='Khấu trừ')
    days = quantity_field(verbose_name='Ngày công thực tế')
    overtime = quantity_field(verbose_name='Tổng giờ tăng ca')
    net = money_field(verbose_name='Tổng thực nhận')
    paid_at = models.DateTimeField('Ngày trả lương',null=True,blank=True)
    payment = models.OneToOneField(Operation,on_delete=models.PROTECT,null=True,blank=True,related_name='payroll_payment')
    class Meta:
        constraints = [models.UniqueConstraint(fields=['member','month'],name='one_payroll_per_month')]
        ordering = ['-month','member_id']
    def clean(self):
        super().clean()
        if self.month and self.month.day!=1:
            raise ValidationError({'month':'Chọn ngày đầu tháng.'})
        if self.standard_days is not None and self.standard_days>31:
            raise ValidationError({'standard_days':'Số công chuẩn không vượt 31.'})


class CareTask(FarmRecord):
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, verbose_name="Đàn / lứa")
    date = models.DateField("Ngày thực hiện", default=timezone.localdate)
    title = models.CharField("Công việc", max_length=200)
    note = models.TextField("Ghi chú", blank=True)
    assignees = models.ManyToManyField(Membership, related_name="care_tasks", verbose_name="Người thực hiện")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    completed_at = models.DateTimeField(null=True, blank=True)
    archived = models.BooleanField("Đã lưu trữ",default=False,editable=False)
    class Meta:
        ordering = ["-date", "-pk"]
    def __str__(self):
        return self.title
