"""Additional fictional fixtures; refuses to run against the working database."""
import os
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from farm.models import Area, Batch, Farm, InventoryItem, LoginAlias, Membership


class Command(BaseCommand):
    help = 'Bổ sung fixture UIUX trên SQLite QA riêng; không dùng DB đang vận hành.'

    @transaction.atomic
    def handle(self, *args, **options):
        database = Path(str(settings.DATABASES['default']['NAME']))
        if database.name != 'uiux-v3-qa.sqlite3' or not os.getenv('FARM360_QA_PASSWORD'):
            raise CommandError('Chỉ chạy trên uiux-v3-qa.sqlite3 với FARM360_QA_PASSWORD.')
        User = get_user_model()
        farm = Farm.objects.get(name='An Nhiên · Dữ liệu thử')
        password = os.environ['FARM360_QA_PASSWORD']
        for username, name, role, grants, assigned in [
            ('qa_finance','Quản lý tài chính QA','manager',['finance','export','approve_livestock','approve_stock'],True),
            ('qa_unassigned','Quản lý chưa giao khu QA','manager',[],False),
            ('qa_noemail','Nhân viên không email QA','employee',[],True),
            ('qa_multi','Tài khoản đa cơ sở QA','owner',[],False)]:
            user, created = User.objects.get_or_create(username=username, defaults={'first_name':name})
            if created:
                user.set_password(password);user.save()
            member, _=Membership.objects.get_or_create(user=user,farm=farm,defaults={'role':role,'grants':grants})
            if assigned:
                member.areas.set(Area.objects.filter(farm=farm))
        user, created=User.objects.get_or_create(username='qa_newowner',defaults={'first_name':'Chủ trại mới QA','email':'new-owner@example.test'})
        if created:
            user.set_password(password);user.save()
        empty,_=Farm.objects.get_or_create(name='QA · Trang trại mới chưa có dữ liệu')
        Membership.objects.get_or_create(user=user,farm=empty,defaults={'role':'owner'})
        other,_=Farm.objects.get_or_create(name='QA · Cơ sở độc lập kiểm tra phạm vi')
        Membership.objects.get_or_create(user=user,farm=other,defaults={'role':'owner'})
        Membership.objects.get_or_create(user=User.objects.get(username='qa_multi'),farm=other,defaults={'role':'employee'})
        batch=Batch.objects.filter(farm=farm,code='GA-1126').get()
        for code,quantity in [('QA-FLOW',100),('QA-TARGET',10)]:
            Batch.objects.get_or_create(farm=farm,code=code,defaults={'name':'Lứa QA chuỗi nghiệp vụ '+code,
                'area':batch.area,'species':batch.species,'breed':batch.breed,'mode':'herd',
                'initial_quantity':quantity,'start_date':batch.start_date})
        InventoryItem.objects.get_or_create(farm=farm,code='QA-MATERIAL',defaults={'name':'Vật tư QA kiểm tra nhập xuất',
            'area':batch.area,'unit':'kg','quantity':0,'min_quantity':10})
        for i in range(21):
            Batch.objects.get_or_create(farm=farm,code=f'QA-PAGE-{i:02}',defaults={'name':f'Lứa kiểm tra tên dài và phân trang số {i:02} — khu vực chăn nuôi thử nghiệm UIUX',
                'area':batch.area,'species':batch.species,'breed':batch.breed,'initial_quantity':0,'start_date':batch.start_date})
        employee=User.objects.get(username='employee')
        LoginAlias.objects.get_or_create(kind='phone',value='+84900000001',defaults={'user':employee,'issued_by':User.objects.get(username='owner')})
        LoginAlias.objects.get_or_create(kind='email',value='employee-uiux@example.test',defaults={'user':employee,'issued_by':User.objects.get(username='owner')})
        self.stdout.write('Fixture UIUX đã sẵn sàng: ba vai trò, finance, không khu, farm trống, đa cơ sở, 21 dòng phân trang và alias giả lập. Không in mật khẩu.')
