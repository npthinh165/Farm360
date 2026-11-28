"""Server-rendered forms keep every selectable relation inside the active farm."""
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone
from PIL import Image

from .models import (Animal, Area, Batch, Breed, CareLog, CustomField, Farm,
    FinanceCategory, Incident, InventoryItem, Membership, Operation, Species, CareTask)
from .permissions import DELEGATABLE, can, scope
from .inline_catalog import install_combos


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(label='Họ và tên', max_length=150)
    email = forms.EmailField(label='Email khôi phục mật khẩu')
    farm_name = forms.CharField(label='Tên trang trại', max_length=160)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ['username', 'first_name', 'email', 'password1', 'password2', 'farm_name']

    def clean_email(self):
        value = self.cleaned_data['email'].lower()
        from .models import LoginAlias
        if (get_user_model().objects.filter(email__iexact=value).exists() or
                get_user_model().objects.filter(username__iexact=value).exists() or
                LoginAlias.objects.filter(kind='email', value=value).exists()):
            raise ValidationError('Email đã được sử dụng.')
        return value


class ProfileForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ['first_name', 'last_name', 'email']
        labels = {'first_name': 'Tên', 'last_name': 'Họ', 'email': 'Email'}

    def clean_email(self):
        value = self.cleaned_data['email'].lower()
        if not value:
            raise ValidationError('Hãy nhập email để khôi phục mật khẩu.')
        if get_user_model().objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise ValidationError('Email đã được sử dụng.')
        return value


class ScopedForm(forms.ModelForm):
    custom_target = None

    def __init__(self, *args, membership=None, **kwargs):
        self.membership = membership
        super().__init__(*args, **kwargs)
        if membership:
            self.instance.farm = membership.farm
        for name, field in self.fields.items():
            labels = {'batch': 'Đàn / lứa nuôi', 'target_batch': 'Đàn / lứa nhận', 'animal': 'Cá thể',
                'item': 'Vật tư', 'area': 'Chuồng / ao / khu', 'species': 'Loài vật nuôi', 'breed': 'Giống vật nuôi',
                'parent': 'Khu vực cấp trên', 'description':'Ghi chú', 'note':'Ghi chú', 'kind':'Loại hình', 'stock_source':'Giao dịch liên quan', 'target_area':'Chuồng / ao đến', 'category': 'Danh mục', 'stock_issue': 'Phiếu cấp phát',
                'stock_source': 'Giao dịch nguồn', 'custom_data': 'Thông tin bổ sung'}
            if name in labels:
                field.label = labels[name]
            if isinstance(field, forms.ModelChoiceField):
                field.empty_label = 'Chọn ' + field.label.lower()
            if isinstance(field, forms.ModelChoiceField) and membership:
                model = field.queryset.model
                if model == Area:
                    field.queryset = scope(field.queryset, membership, 'pk')
                elif model in (Batch, InventoryItem, Operation, Incident):
                    field.queryset = scope(field.queryset, membership)
                elif model in (Animal, CareLog):
                    field.queryset = scope(field.queryset, membership, 'batch__area')
                elif model in (Species, Breed, FinanceCategory, CustomField):
                    field.queryset = field.queryset.filter(farm=membership.farm)
            if isinstance(field, forms.DateTimeField):
                field.widget = forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'})
            elif isinstance(field, forms.DateField):
                field.widget = forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})
            elif isinstance(field, forms.DecimalField):
                field.widget.attrs.update({'inputmode': 'decimal', 'min': '0', 'step': 'any'})
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs['rows'] = 3
        # Keep legacy identifiers in storage, never request them in the UI.
        if 'code' in self.fields and self._meta.model in (Area, Batch, Animal, InventoryItem):
            self.fields.pop('code')
            if not self.instance.pk:
                from .inline_catalog import next_code
                # Older clients may still submit a code; new UI never asks for one.
                legacy=str(self.data.get('code','')).strip() if self.is_bound else ''
                self.instance.code = legacy or next_code(self._meta.model,self.instance.farm,str(self.data.get('name','')) or uuid.uuid4().hex)
        self.custom_definitions = []
        if self.custom_target and membership:
            species_id = self.data.get('species') if self.is_bound else getattr(self.instance, 'species_id', None) or self.initial.get('species')
            batch_id = self.data.get('batch') if self.is_bound else getattr(self.instance, 'batch_id', None) or self.initial.get('batch')
            if batch_id and str(batch_id).isdigit():
                batch = scope(Batch.objects.all(), membership).filter(pk=batch_id).first()
                if batch:
                    species_id = batch.species_id
            definitions = CustomField.objects.filter(farm=membership.farm, target=self.custom_target, active=True)
            condition = Q(species__isnull=True)
            if species_id and str(species_id).isdigit():
                condition |= Q(species_id=species_id)
            definitions = definitions.filter(condition)
            for definition in definitions:
                options = {'label': definition.label + (f' ({definition.unit})' if definition.unit else ''),
                    'required': definition.required, 'help_text': definition.description}
                if definition.data_type == 'number':
                    field = forms.DecimalField(max_digits=16, decimal_places=3, **options)
                elif definition.data_type == 'date':
                    field = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), **options)
                elif definition.data_type == 'choice':
                    field = forms.ChoiceField(choices=[('', '— Chọn —')] + [(v, v) for v in definition.options], **options)
                else:
                    field = forms.CharField(max_length=2000, **options)
                field.initial = (self.instance.custom_data or {}).get(definition.key, '')
                self.fields['custom_' + definition.key] = field
                self.custom_definitions.append(definition)

    def _update_errors(self, errors):
        if hasattr(errors,'error_dict'):
            mapped={}
            for name, values in errors.error_dict.items():
                mapped.setdefault(name if name in self.fields else '__all__',[]).extend(values)
            errors=ValidationError(mapped)
        super()._update_errors(errors)

    def clean(self):
        data = super().clean()
        if self.custom_target and hasattr(self.instance,'custom_data'):
            values = dict(self.instance.custom_data or {})
            for definition in self.custom_definitions:
                value = data.get('custom_' + definition.key)
                if value is not None:
                    values[definition.key] = str(value)
            self.instance.custom_data = values
        return data


class FarmForm(forms.ModelForm):
    class Meta:
        model = Farm
        fields = ['name', 'address', 'phone', 'description']


class AreaForm(ScopedForm):
    custom_target = 'area'
    class Meta:
        model = Area
        fields = ['code', 'name', 'kind', 'active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [('barn','Chuồng nuôi'),('pond','Ao nuôi'),('pasture','Khu chăn thả'),('production','Khu sản xuất'),('other','Khác')]
        if self.instance.pk and self.instance.kind not in dict(choices):
            choices.append((self.instance.kind,self.instance.kind))
        self.fields['kind'].widget = forms.RadioSelect(choices=choices)
        self.fields['name'].label='Tên chuồng / ao / khu'
        self.fields['kind'].label='Loại hình'
        self.order_fields(['name','parent','kind','active'])

    def clean_kind(self):
        value=self.cleaned_data['kind']
        if value not in dict(self.fields['kind'].widget.choices):
            raise ValidationError('Loại khu không hợp lệ.')
        return value

    def clean(self):
        data=super().clean()
        if self.membership and self.membership.role!='owner' and not self.instance.pk:
            raise ValidationError('Chỉ chủ trang trại được tạo chuồng / ao mới.')
        return data


class SpeciesForm(ScopedForm):
    class Meta:
        model = Species
        fields = ['name', 'category', 'unit', 'active']


class BreedForm(ScopedForm):
    class Meta:
        model = Breed
        fields = ['species', 'name', 'active']


class BatchForm(ScopedForm):
    custom_target = 'batch'
    class Meta:
        model = Batch
        fields = ['code', 'name', 'area', 'species', 'breed', 'start_date', 'initial_quantity']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for name in ['area', 'species', 'initial_quantity']:
                self.fields[name].disabled = True
        self.order_fields(['name','code','species','breed','initial_quantity','area','mode','start_date'])
        self.fields['area'].label = 'Chuồng / ao / bãi thả'
        self.fields['breed'].queryset = self.fields['breed'].queryset.filter(Q(active=True)|Q(pk=self.instance.breed_id))
        self.fields['start_date'].required = bool(self.instance.pk)
        self.fields['initial_quantity'].widget.attrs['step'] = '1'
        self.fields['initial_quantity'].help_text = 'Sau khi tạo, số lượng chỉ thay đổi qua phiếu nhập, xuất hoặc hao hụt được xác nhận.'

    def clean(self):
        data = super().clean()
        data['start_date'] = data.get('start_date') or timezone.localdate()
        if data.get('area') and not data['area'].active:
            self.add_error('area', 'Khu vực đã ngừng sử dụng.')
        if data.get('species') and not data['species'].active:
            self.add_error('species', 'Loài đã ngừng sử dụng.')
        return data


class ItemForm(ScopedForm):
    purchase_quantity = forms.DecimalField(label='Số lượng nhập ban đầu', min_value=0, max_digits=16, decimal_places=3, required=False)
    purchase_price = forms.DecimalField(label='Giá nhập / đơn vị (đ)', min_value=0, max_digits=18, decimal_places=2, required=False)
    purchase_total = forms.DecimalField(label='Tổng tiền nhập (đ)', min_value=0, max_digits=18, decimal_places=2, required=False)
    purchase_finance = forms.BooleanField(label='Tự động ghi vào sổ Thu chi', initial=True, required=False)
    purchase_token = forms.UUIDField(label='Mã phiên nhập kho',widget=forms.HiddenInput,initial=uuid.uuid4,required=False)
    class Meta:
        model = InventoryItem
        fields = ['area', 'code', 'name', 'category', 'unit', 'min_quantity', 'active', 'note']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['unit'].widget.attrs['list']='farm-units'
        if self.instance.pk or not can(self.membership,'submit'):
            for name in ('purchase_quantity','purchase_price','purchase_total','purchase_finance','purchase_token'): self.fields.pop(name,None)
        if self.instance.pk:
            self.fields['area'].disabled = True
            if self.instance.operations.exists():
                self.fields['unit'].disabled = True

    def clean(self):
        data=super().clean()
        q=data.get('purchase_quantity') or Decimal(0)
        p=data.get('purchase_price') or Decimal(0)
        t=data.get('purchase_total')
        if (p or t) and not q: self.add_error('purchase_quantity','Nhập số lượng nếu có giá nhập.')
        try:
            if q and t is not None and p and (q*p).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)!=t: self.add_error('purchase_total','Tổng tiền phải khớp số lượng × đơn giá; chỉ nhập tổng nếu cần giá bình quân làm tròn.')
            if q and t is not None and not p: p=(t/q).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        except InvalidOperation: self.add_error('purchase_total','Giá trị vượt giới hạn.')
        data['purchase_price']=p
        return data


class CategoryForm(ScopedForm):
    class Meta:
        model = FinanceCategory
        fields = ['name', 'kind', 'active']


class CustomFieldForm(ScopedForm):
    option_lines = forms.CharField(label='Danh sách lựa chọn', required=False,
        widget=forms.Textarea(attrs={'rows': 4}), help_text='Mỗi dòng một lựa chọn. Chỉ dùng cho kiểu Lựa chọn.')
    class Meta:
        model = CustomField
        fields = ['target', 'species', 'key', 'label', 'description', 'data_type', 'unit', 'required', 'active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop('key', None)
        if not self.instance.pk:
            self.fields['target'].choices=[(k,v) for k,v in self.fields['target'].choices if k!='animal']
        if not self.instance.pk: self.instance.key = str(self.data.get('key','')).strip() or 'f_' + uuid.uuid4().hex[:24]
        self.fields['option_lines'].initial = '\n'.join(self.instance.options or [])
        if self.instance.pk:
            for field in ['target', 'species', 'data_type']:
                self.fields[field].disabled = True

    def clean(self):
        data = super().clean()
        self.instance.options = list(dict.fromkeys(line.strip() for line in data.get('option_lines', '').splitlines() if line.strip()))
        if self.instance.pk:
            original = CustomField.objects.get(pk=self.instance.pk)
            if not set(original.options).issubset(self.instance.options):
                self.add_error('option_lines', 'Giữ các lựa chọn đã có để bảo toàn dữ liệu lịch sử. Có thể thêm lựa chọn mới.')
        return data


class MemberForm(ScopedForm):
    username = forms.CharField(label='Tên đăng nhập (không bắt buộc)', max_length=150, required=False, help_text='Bỏ trống nếu chỉ lưu hồ sơ quản lý, chấm công hoặc tính lương.')
    full_name = forms.CharField(label='Họ và tên', max_length=150)
    email = forms.EmailField(label='Email liên hệ',required=False,help_text='Không bắt buộc; email liên hệ không tự thay đổi định danh đăng nhập.')
    password = forms.CharField(label='Mật khẩu ban đầu', required=False, widget=forms.PasswordInput,
        help_text='Để trống nếu chỉ tạo hồ sơ nhân sự. Nếu tạo tài khoản mới: tối thiểu 10 ký tự và đổi mật khẩu lần đầu.')
    grants = forms.MultipleChoiceField(label='Quyền được ủy quyền', required=False, widget=forms.CheckboxSelectMultiple,
        choices=[('configure', 'Cấu hình danh mục / biểu mẫu'), ('finance', 'Quản lý và xác nhận tài chính'),
            ('stock_adjust', 'Duyệt kiểm kê kho'), ('close_batch', 'Kết thúc lứa'), ('export', 'Xuất dữ liệu'),
            ('stock_write','Quản lý kho'), ('approve_stock','Duyệt nhập / xuất kho'), ('approve_livestock','Duyệt biến động đàn'), ('attendance', 'Quản lý chấm công'), ('payroll', 'Quản lý bảng lương'), ('delete_records','Xóa bản ghi trong phạm vi được cấp')])
    class Meta:
        model = Membership
        fields = ['username', 'full_name', 'email', 'password', 'role', 'job_title', 'phone', 'areas', 'grants', 'active']
        widgets = {'areas': forms.CheckboxSelectMultiple}
        labels = {'areas': 'Chuồng / ao / khu phụ trách'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['areas'].queryset = Area.objects.filter(farm=self.membership.farm)
        self.order_fields(['full_name','role','job_title','phone','areas','active','email','username','password','grants'])
        if self.instance.pk:
            user = self.instance.user
            self.fields['full_name'].initial = str(self.instance)
            self.fields['email'].initial = self.instance.contact_email or (user.email if user else '')
            self.fields['grants'].initial = [g for g in self.instance.grants if g != 'individual_write']
        if self.instance.pk and self.instance.user_id:
            user = self.instance.user
            self.fields['username'].initial = user.username
            self.fields['username'].disabled = True
            self.fields['password'].disabled = True

    def clean(self):
        data = super().clean()
        user = get_user_model().objects.filter(username=data.get('username')).first()
        linking = not self.instance.user_id
        if linking and user and Membership.objects.filter(farm=self.membership.farm, user=user).exists():
            self.add_error('username', 'Tài khoản đã tham gia trang trại này.')
        if linking and not data.get('username') and data.get('password'):
            self.add_error('username', 'Nhập tên đăng nhập nếu muốn tạo tài khoản.')
        if linking and not data.get('username') and data.get('role') == 'owner':
            self.add_error('username', 'Chủ trang trại phải có tài khoản.')
        if linking and data.get('username') and not user:
            if not data.get('password'):
                self.add_error('password', 'Hãy nhập mật khẩu cho tài khoản mới.')
            else:
                from django.contrib.auth.password_validation import validate_password
                try:
                    validate_password(data['password'], get_user_model()(username=data.get('username'), email=data.get('email')))
                except ValidationError as exc:
                    self.add_error('password', exc)
        if self.instance.pk and self.instance.role == 'owner' and (data.get('role') != 'owner' or not data.get('active')):
            owners = Membership.objects.filter(farm=self.membership.farm, role='owner', active=True).exclude(pk=self.instance.pk)
            if not owners.exists():
                raise ValidationError('Trang trại phải còn ít nhất một chủ sở hữu đang hoạt động.')
        if data.get('role') == 'employee' and set(data.get('grants', [])) & {'finance','attendance','payroll','approve_livestock','approve_stock','stock_adjust','close_batch','delete_records'}:
            self.add_error('grants', 'Quyền duyệt, tài chính, chấm công và bảng lương chỉ ủy quyền cho quản lý.')
        return data


class OperationForm(ScopedForm):
    sale_method = forms.ChoiceField(label='Phương thức tính tiền', choices=[('unit_price','Tính theo số lượng & đơn giá'),('fixed','Nhập trực tiếp tổng tiền (bán khoán / trọn gói)')], widget=forms.RadioSelect, required=False, initial='unit_price')
    whole_batch = forms.BooleanField(label='Toàn bộ đàn (không cần đếm lại)', required=False)
    unit = forms.CharField(label='Đơn vị tính tiền', max_length=30, required=False, widget=forms.TextInput(attrs={'list':'farm-units'}))

    purchase_total = forms.DecimalField(label='Tổng tiền nhập (đ)',min_value=0,max_digits=18,decimal_places=2,required=False)
    auto_finance = forms.BooleanField(label='Tự động ghi vào sổ Thu chi', required=False, initial=True)
    care_kind = forms.ChoiceField(label='Hoạt động chăm sóc', required=False, choices=[('', 'Chỉ xuất kho'), ('feeding','Cho ăn'), ('medicine','Dùng thuốc')])
    token = forms.UUIDField(label='Mã phiên lưu',widget=forms.HiddenInput, initial=uuid.uuid4)
    loss_reason = forms.ChoiceField(label='Nguyên nhân / mô tả', required=False,
        choices=[('', 'Chọn nguyên nhân')] + [(label, label) for label in ['Bệnh dịch', 'Còi cọc/Yếu', 'Thời tiết', 'Tai nạn', 'Chưa xác định', 'Khác']], widget=forms.RadioSelect)
    class Meta:
        model = Operation
        fields = ['date', 'area', 'batch', 'target_batch', 'animal', 'item', 'quantity', 'unit_price', 'amount', 'goods',
            'category', 'description', 'counterparty', 'reference', 'production_cost', 'stock_source', 'lot', 'expires_on', 'auto_finance', 'care_kind', 'billing_quantity','unit','estimated','target_area','task','sale_method']

    def __init__(self, *args, kind=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind or self.instance.kind
        self.instance.kind = self.kind
        common = {'date', 'description', 'counterparty', 'token'}
        if self.kind in {'animal_in', 'animal_out', 'loss', 'transfer', 'close'}:
            wanted = common | {'batch', 'quantity'}
            if self.kind in {'animal_in', 'animal_out'}:
                wanted |= {'unit_price', 'goods'}
            if self.kind == 'animal_out': wanted |= {'billing_quantity','unit','sale_method','amount'}
            if self.kind in {'animal_out','loss','transfer'}: wanted |= {'estimated','whole_batch'}
            if self.kind == 'transfer':
                wanted |= {'target_batch','target_area'}
            if self.kind == 'close':
                wanted.discard('quantity')
            if self.kind == 'loss':
                wanted.add('loss_reason')
                wanted -= {'counterparty', 'reference'}
        elif self.kind in {'stock_in', 'stock_out', 'stock_count'}:
            wanted = common | {'item', 'quantity'}
            if self.kind == 'stock_in':
                wanted |= {'unit_price', 'lot', 'expires_on', 'auto_finance','purchase_total'}
            if self.kind == 'stock_out':
                wanted |= {'batch', 'care_kind','task'}
            if self.kind == 'stock_count':
                self.fields['quantity'].label = 'Số lượng kiểm đếm thực tế'
            elif self.kind=='stock_in':
                self.fields['quantity'].label='Số lượng nhập thêm'
            else:
                self.fields['quantity'].label='Lượng thực tế xuất / sử dụng'
        else:
            wanted = common | {'area', 'batch', 'category', 'quantity', 'unit_price', 'amount', 'production_cost', 'stock_source', 'goods','unit'}
            self.fields['category'].queryset = self.fields['category'].queryset.filter(kind=self.kind, active=True)
            source_kinds = ['stock_in', 'animal_in'] if self.kind == 'expense' else ['animal_out']
            self.fields['stock_source'].queryset = self.fields['stock_source'].queryset.filter(kind__in=source_kinds, status='approved', correction_of__isnull=True).exclude(corrections__status='approved')
            self.fields['stock_source'].help_text = 'Khoản chi mua dự trữ liên kết phiếu nhập kho; không cộng lại vào chi phí sử dụng vật tư.'
            self.fields['quantity'].required = False
            self.fields['unit_price'].required = False
        for name in list(self.fields):
            if name not in wanted:
                del self.fields[name]
        for name in ('batch', 'target_batch'):
            if name in self.fields:
                self.fields[name].queryset = self.fields[name].queryset.filter(closed=False)
                if not self.is_bound and not self.instance.pk and (name=='target_batch' or self.kind in {'animal_out','loss','transfer','stock_out'}):
                    from .batch_history import active
                    self.fields[name].queryset = active(self.fields[name].queryset)
        if 'batch' in self.fields:
            self.fields['batch'].required = self.kind in {'animal_in', 'animal_out', 'loss', 'transfer', 'close'} or (self.kind=='stock_out' and bool(self.data.get('care_kind') if self.is_bound else self.initial.get('care_kind') or self.instance.care_kind))
        if 'item' in self.fields:
            self.fields['item'].required = True
            self.fields['item'].queryset = self.fields['item'].queryset.filter(active=True)
        if 'description' in self.fields:
            self.fields['description'].required = False
            self.fields['description'].label = 'Ghi chú'
        if 'task' in self.fields:
            from .tasks import visible_tasks
            self.fields['task'].queryset = visible_tasks(self.membership).filter(completed_at__isnull=True)
        if self.instance.pk and self.instance.task_id:
            self.fields['task'].queryset = CareTask.objects.filter(farm=self.membership.farm).filter(Q(pk__in=self.fields['task'].queryset.values('pk')) | Q(pk=self.instance.task_id))
            self.fields['task'].disabled=True
            self.fields['task'].required = False
        if self.kind in {'income','expense'}:
            self.fields['area'].required=False
            self.fields['area'].help_text='Tự lấy theo đàn đã chọn. Nếu không gắn đàn, chọn nơi ghi nhận thu chi.'
            self.fields['category'].label = 'Danh mục thu' if self.kind == 'income' else 'Danh mục chi'
            self.fields['amount'].required = False
        if self.kind in {'animal_out','loss','transfer'}:
            self.fields['quantity'].required = False
            self.fields['quantity'].label = 'Số con thực tế / ước tính'
            self.fields['quantity'].help_text = 'Nhập số con ước tính nếu đàn lớn, hoặc chọn toàn bộ đàn.'
        if self.kind == 'animal_out':
            self.fields['amount'].required = False
            self.fields['amount'].label = 'Tổng tiền bán (đ)'
            self.fields['amount'].help_text = 'Nhập trực tiếp nếu bán khoán; không cần đơn giá.'
            self.fields['unit_price'].label = 'Đơn giá theo đơn vị bán (đ)'
            self.fields['unit'].initial = 'con'
            self.fields['billing_quantity'].required = False
            self.fields['billing_quantity'].label = 'Số lượng dùng để tính tiền'
            self.fields['billing_quantity'].help_text = 'Nếu bán theo con, có thể để trống để dùng số con giảm đàn.'
            self.fields['unit_price'].required = False
        if self.kind == 'transfer':
            self.fields['target_batch'].required = False
            self.fields['target_batch'].label = 'Đàn nhận (bỏ trống để tạo đàn tại nơi đến)'
        self.order_fields(['date','batch','area','target_area','target_batch','whole_batch','estimated','quantity','sale_method','unit','billing_quantity','unit_price','amount','category','task','item','care_kind','description'])
        if self.kind == 'loss':
            self.fields['description'].required = False
            self.fields['description'].label = 'Ghi chú'
            self.fields['description'].help_text = 'Có thể bỏ trống.'
            if self.instance.pk and not self.is_bound:
                text = self.instance.description
                reason, separator, note = text.partition(' — ')
                valid_reasons = dict(self.fields['loss_reason'].choices)
                if reason in valid_reasons and reason != 'Khác':
                    self.initial['loss_reason'] = reason
                    self.initial['description'] = note if separator else ''
                elif text:
                    self.initial['loss_reason'] = 'Khác'
                    self.initial['description'] = text
        if not self.instance.pk and not self.is_bound and 'quantity' in self.fields and self.kind not in {'stock_count', 'income', 'expense'}:
            self.initial['quantity'] = None
        if self.kind in {'animal_in', 'animal_out', 'loss', 'transfer'}:
            self.fields['quantity'].widget.attrs.update({'step': '1', 'inputmode': 'numeric', 'min': '1'})
        if self.kind in {'income', 'expense'}:
            self.fields['amount'].help_text = 'Nhập tổng tiền trực tiếp cho khoản đơn lẻ, hoặc tính từ số lượng × đơn giá.'
        if self.kind == 'stock_in':
            self.fields['unit_price'].required=False
            self.fields['purchase_total'].help_text='Có thể nhập đơn giá hoặc tổng tiền; nếu nhập cả hai, giá trị phải khớp.'
            if not self.instance.pk: self.initial['auto_finance'] = True
            elif self.instance.receipt_total is not None:
                self.initial['purchase_total']=self.instance.receipt_total
                if (self.instance.quantity*self.instance.unit_price).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)!=self.instance.receipt_total: self.initial['unit_price']=None
        if self.kind == 'stock_out' and self.initial.get('care_kind'):
            self.fields['care_kind'].initial = self.initial['care_kind']
        if self.instance.pk:
            self.fields['token'].initial = self.instance.idempotency_key
        self.care_definitions = []
        direct_care = self.data.get('care_kind') if self.is_bound else self.initial.get('care_kind') or self.instance.care_kind
        if self.kind == 'stock_out' and direct_care in ('feeding','medicine'):
            self.custom_target = 'stock_care'
            batch_id = self.data.get('batch') if self.is_bound else self.initial.get('batch') or self.instance.batch_id
            batch = scope(Batch.objects.all(),self.membership).filter(pk=batch_id).first() if str(batch_id).isdigit() else None
            defs = CustomField.objects.filter(farm=self.membership.farm,target='care',active=True)
            defs = defs.filter(Q(species__isnull=True)|Q(species=batch.species)) if batch else defs.filter(species__isnull=True)
            for definition in defs:
                opts={'label':definition.label+(f' ({definition.unit})' if definition.unit else ''),'required':definition.required,'help_text':definition.description}
                if definition.data_type=='number': field=forms.DecimalField(max_digits=16,decimal_places=3,**opts)
                elif definition.data_type=='date': field=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}),**opts)
                elif definition.data_type=='choice': field=forms.ChoiceField(choices=[('','— Chọn —')]+[(v,v) for v in definition.options],**opts)
                else: field=forms.CharField(max_length=2000,**opts)
                field.initial=(self.instance.care_data or {}).get(definition.key,'')
                self.fields['custom_'+definition.key]=field
                self.care_definitions.append(definition)

    def clean(self):
        data = super().clean()
        batch, item = data.get('batch'), data.get('item')
        if self.kind == 'stock_out' and data.get('care_kind'):
            if not can(self.membership,'care'):
                self.add_error('care_kind','Bạn chưa có quyền ghi chăm sóc.')
            from .services import validate_custom_data
            if batch and not self.errors:
                try:
                    values={d.key:str(data['custom_'+d.key]) if data.get('custom_'+d.key) is not None else '' for d in self.care_definitions}
                    self.instance.care_data=validate_custom_data(self.membership.farm,'care',values,batch.species,self.instance.care_data or {})
                except ValidationError as exc: self.add_error(None,exc)
        elif self.kind=='stock_out':
            self.instance.care_data={} 
        if self.kind == 'animal_out':
            self.instance.auto_finance = True
        if self.kind == 'loss':
            reason = data.get('loss_reason', '')
            note = data.get('description', '').strip()
            if reason and reason != 'Khác':
                data['description'] = reason + (' — ' + note if note else '')
        quantity = data.get('quantity')
        if self.kind in {'animal_out','loss','transfer'}:
            if data.get('whole_batch') and batch:
                quantity = data['quantity'] = batch.current_quantity
                data['estimated'] = True
            if not quantity or quantity <= 0:
                self.add_error('quantity','Nhập số con thực tế / ước tính hoặc chọn toàn bộ đàn.')
            if self.kind == 'transfer' and not data.get('target_area') and not data.get('target_batch'):
                self.add_error('target_area','Chọn nơi đến trong trang trại.')
        if self.kind == 'animal_out':
            method = data['sale_method'] = data.get('sale_method') or 'unit_price'
            self.instance.sale_method = method
            if method == 'fixed':
                if not data.get('amount') or data['amount'] <= 0:
                    self.add_error('amount','Nhập tổng tiền bán lớn hơn 0.')
                data['unit_price'] = Decimal(0)
                data['billing_quantity'] = None
                data['unit'] = 'lô'
            else:
                data['unit'] = (data.get('unit') or 'con').strip() or 'con'
                if data['unit'] == 'con' and data.get('billing_quantity') is None:
                    data['billing_quantity'] = quantity
                if not data.get('billing_quantity'):
                    self.add_error('billing_quantity','Nhập lượng bán theo đơn vị đã chọn.')
                if not data.get('unit_price') or data['unit_price'] <= 0:
                    self.add_error('unit_price','Nhập đơn giá bán lớn hơn 0.')
                try:
                    data['amount'] = ((data.get('billing_quantity') or Decimal(0)) * (data.get('unit_price') or Decimal(0))).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
                    if data['amount'] >= Decimal('1e16'): self.add_error('amount','Tổng tiền vượt giới hạn lưu trữ.')
                except InvalidOperation:
                    self.add_error('amount','Tổng tiền vượt giới hạn lưu trữ.')
        if self.kind in {'income','expense'}:
            data['unit']=(data.get('unit') or '').strip()
            if data.get('quantity') and not data.get('unit'):
                self.add_error('unit','Nhập đơn vị tính tiền (ví dụ kg, bao, chai).')
            if data.get('amount') is None:
                data['amount'] = ((data.get('quantity') or Decimal(0))*(data.get('unit_price') or Decimal(0))).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        if self.kind=='stock_in':
            self.instance.receipt_total=None
            if quantity and data.get('purchase_total') is not None:
                try:
                    total=data['purchase_total']; price=data.get('unit_price') or Decimal(0)
                    if price and (quantity*price).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)!=total: self.add_error('purchase_total','Tổng tiền không khớp số lượng × đơn giá. Nếu chỉ biết tổng, để trống đơn giá.')
                    data['unit_price']=price or (total/quantity).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
                    self.instance.receipt_total=total
                except InvalidOperation: self.add_error('purchase_total','Giá trị vượt giới hạn.')
        if batch and quantity is not None and self.kind in {'loss', 'animal_out', 'transfer'} and quantity > batch.current_quantity:
            self.add_error('quantity', 'Số lượng vượt số vật nuôi hiện tại. Hãy kiểm tra lại đàn.')
        if item and quantity is not None and self.kind == 'stock_out' and quantity > item.quantity:
            self.add_error('quantity', 'Lượng xuất vượt tồn kho hiện tại.')
        if batch:
            self.instance.area = batch.area
            if 'area' in self.fields: data['area']=batch.area
        elif item:
            self.instance.area = item.area
        elif data.get('area'):
            self.instance.area = data['area']
        if not self.instance.area_id:
            if self.kind in {'income','expense'}:
                areas=scope(Area.objects.filter(active=True),self.membership,'pk')
                if areas.count()==1: self.instance.area=data['area']=areas.first()
                else: self.add_error('area','Chọn chuồng / ao hoặc đàn liên quan.')
            else: raise ValidationError('Hãy chọn chuồng / ao hoặc đối tượng liên quan.')
        if data.get('stock_source') and data['stock_source'].kind == 'stock_in':
            data['production_cost'] = False
        for name in ('quantity', 'unit_price'):
            if name in data and data[name] is None:
                data[name] = Decimal('0')
        if self.kind in {'income', 'expense'} and data.get('quantity') and data.get('unit_price'):
            try:
                total = (data['quantity'] * data['unit_price']).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
                if data.get('amount') != total:
                    self.add_error('amount', f'Tổng tiền phải bằng số lượng × đơn giá: {total}.')
            except InvalidOperation:
                self.add_error('amount', 'Giá trị vượt giới hạn. Hãy kiểm tra số lượng và đơn giá.')
        return data


class CareForm(ScopedForm):
    custom_target = 'care'
    item = forms.ModelChoiceField(label='Vật tư đã sử dụng', queryset=InventoryItem.objects.none(), required=False)
    usage_token = forms.UUIDField(label='Mã phiên lưu nhật ký',widget=forms.HiddenInput, initial=uuid.uuid4, required=False)
    class Meta:
        model = CareLog
        fields = ['batch', 'date', 'kind', 'item', 'quantity', 'task', 'note', 'stock_issue']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['batch'].queryset = self.fields['batch'].queryset.filter(closed=False)
        if not self.instance.pk:
            from .batch_history import active
            self.fields['batch'].queryset=active(self.fields['batch'].queryset)
        from .tasks import visible_tasks
        self.fields['task'].queryset = visible_tasks(self.membership).filter(completed_at__isnull=True)
        if self.instance.pk and self.instance.task_id:
            self.fields['task'].queryset = CareTask.objects.filter(farm=self.membership.farm).filter(Q(pk__in=self.fields['task'].queryset.values('pk')) | Q(pk=self.instance.task_id))
            self.fields['task'].disabled=True
        self.fields['stock_issue'].queryset = self.fields['stock_issue'].queryset.filter(kind='stock_out', status='approved').exclude(corrections__status='approved')
        # Retain old POST clients and linked records, but never ask the user to pick a ledger document.
        self.fields['stock_issue'].widget = forms.HiddenInput()
        self.fields['stock_issue'].required=False
        self.fields['item'].queryset=scope(InventoryItem.objects.filter(Q(active=True)|Q(pk=self.instance.stock_issue.item_id if self.instance.pk and self.instance.stock_issue_id else None)),self.membership)
        self.fields['item'].help_text='Tồn kho được lấy tự động. Chỉ nhập lượng thực tế sử dụng.'
        if self.instance.pk and self.instance.stock_issue_id:
            self.fields['item'].initial=self.instance.stock_issue.item_id
            for name in ('batch','kind','quantity','item','stock_issue','date'):
                self.fields[name].disabled=True
        self.fields['quantity'].required=False
        self.fields['quantity'].label='Lượng thực tế sử dụng'
        self.order_fields(['batch','date','kind','item','quantity','task','note','stock_issue','usage_token'])

    def clean(self):
        data=super().clean()
        item=data.get('item'); issue=data.get('stock_issue'); kind=data.get('kind')
        data['quantity']=data.get('quantity') or Decimal(0)
        if kind in ('feeding','medicine') and not issue:
            if not item: self.add_error('item','Chọn vật tư thực tế sử dụng.')
            elif item.category not in ({'feed'} if kind=='feeding' else {'medicine','vaccine'}): self.add_error('item','Chọn đúng nhóm vật tư.')
            if data['quantity']<=0: self.add_error('quantity','Nhập lượng sử dụng lớn hơn 0.')
            elif item and data['quantity']>item.quantity: self.add_error('quantity','Lượng sử dụng vượt tồn kho hiện tại.')
        elif not issue and (item or data['quantity']):
            self.add_error('item','Chọn hoạt động Cho ăn hoặc Dùng thuốc để ghi vật tư.')
        return data

    def _post_clean(self):
        # The ledger creates the final CareLog only when approval succeeds.
        if 'quantity' in self.cleaned_data and self.cleaned_data.get('item') and not self.cleaned_data.get('stock_issue') and self.cleaned_data.get('kind') in ('feeding','medicine'):
            q=self.cleaned_data['quantity']; self.cleaned_data['quantity']=Decimal(0)
            try: super()._post_clean()
            finally: self.cleaned_data['quantity']=q; self.instance.quantity=q
        else: super()._post_clean()


class IncidentForm(ScopedForm):
    class Meta:
        model = Incident
        fields = ['area', 'batch', 'title', 'affected_quantity','description', 'severity', 'image', 'status', 'resolution']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['area'].required=False
        self.fields['description'].required=False
        self.fields['image'].help_text = 'PNG, JPEG hoặc WebP; tối đa 5 MB và 20 megapixel. Chỉ người có quyền trong khu vực được xem ảnh.'
        self.fields['image'].widget = forms.FileInput(attrs={'accept':'image/png,image/jpeg,image/webp'})
        if self.instance.pk and self.instance.image:
            self.fields['image'].help_text += ' Đã có ảnh tại trang chi tiết; chọn ảnh mới để thay thế.'
        if self.membership.role == 'employee':
            self.fields.pop('status')
            self.fields.pop('resolution')

    def clean(self):
        data=super().clean()
        if data.get('batch'):
            data['area']=data['batch'].area
        if not data.get('area'):
            self.add_error('area','Chọn chuồng / ao hoặc đàn nuôi.')
        return data

    def clean_image(self):
        upload = self.cleaned_data.get('image')
        if not upload or not hasattr(upload, 'content_type'):
            return upload
        if upload.size > 5 * 1024 * 1024:
            raise ValidationError('Ảnh tối đa 5 MB.')
        try:
            with Image.open(upload) as source:
                if source.format not in {'PNG', 'JPEG', 'WEBP'}:
                    raise ValueError('Unsupported image format')
                if source.width * source.height > 20_000_000:
                    raise ValueError('Image too large')
                source.load()
                source.thumbnail((2000, 2000))
                out = BytesIO()
                source.convert('RGB').save(out, 'JPEG', quality=85)
            return ContentFile(out.getvalue(), name=uuid.uuid4().hex + '.jpg')
        except Exception as exc:
            raise ValidationError('Chỉ nhận ảnh PNG/JPEG/WebP hợp lệ, tối đa 20 megapixel.') from exc
