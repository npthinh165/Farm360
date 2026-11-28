"""Create a complete, isolated fictional demo farm via the production ledger."""
import os
from datetime import timedelta, datetime, time
from decimal import Decimal
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from farm.models import (Area, Batch, Breed, CareLog, CareTask, Farm, FinanceCategory, Incident,
    InventoryItem, Membership, Operation, Species, Attendance, Payroll, FarmLayout, LayoutPin)
from farm.defaults import seed_defaults
from farm.services import review_operation, submit_operation, save_care, audit
from farm.payroll import totals

DEMO_NAME='An Nhiên · Trang trại demo V11'
DEMO_PASSWORD='Farm360Demo!2026'
ACCOUNTS=[('demo_owner','Chủ trang trại An','owner',[]),
          ('demo_manager','Quản lý Hương','manager',['approve_livestock','approve_stock','finance','export','attendance','payroll','configure','stock_adjust','close_batch','delete_records']),
          ('demo_manager_basic','Quản lý Nam','manager',[]),
          ('demo_employee','Nhân viên Bình','employee',[]),
          ('demo_employee2','Nhân viên Mai','employee',[])]

class Command(BaseCommand):
    help='Tạo trang trại demo V11, không ghi đè trang trại hoặc tài khoản đang có. Chỉ sử dụng dữ liệu giả lập.'
    def add_arguments(self,parser):
        parser.add_argument('--password',help='Mật khẩu demo riêng; mặc định dùng mật khẩu trong hướng dẫn bàn giao.')

    @transaction.atomic
    def handle(self,*args,**options):
        User=get_user_model(); usernames=[x[0] for x in ACCOUNTS]
        if Farm.objects.filter(name=DEMO_NAME).exists() or User.objects.filter(username__in=usernames).exists():
            if Farm.objects.filter(name=DEMO_NAME).count()==1 and User.objects.filter(username__in=usernames,memberships__farm__name=DEMO_NAME).distinct().count()==len(usernames):
                self.stdout.write('Trang trại demo V11 đã tồn tại; giữ nguyên dữ liệu và mật khẩu.'); return
            raise CommandError('Trùng tên trang trại hoặc tài khoản demo. Không ghi đè dữ liệu.')
        password=options.get('password') or os.getenv('FARM360_DEMO_PASSWORD')
        if getattr(settings, 'FARM360_PROXY_SECRET', None) and (not password or password == DEMO_PASSWORD):
            raise CommandError('Cloud demo requires a unique password; do not use the public local demo password.')
        password=password or DEMO_PASSWORD
        validate_password(password)
        farm=Farm.objects.create(name=DEMO_NAME,address='Quảng Bình (giả lập)',description='Dữ liệu minh họa vận hành; không phải dữ liệu thật.')
        seed_defaults(farm)
        users={}; members={}
        for username,name,role,grants in ACCOUNTS:
            user=User.objects.create_user(username,email=username+'@example.test',first_name=name,password=password)
            users[username]=user; members[username]=Membership.objects.create(farm=farm,user=user,display_name=name,role=role,grants=grants,job_title={'owner':'Điều hành','manager':'Quản lý sản xuất','employee':'Chăm sóc vật nuôi'}[role])
        owner=users['demo_owner']; manager=users['demo_manager']; employee=users['demo_employee']
        areas={code:Area.objects.create(farm=farm,code=code,name=name,kind=kind) for code,name,kind in [('A1','Chuồng gà A1','barn'),('A2','Chuồng gà A2','barn'),('A3','Chuồng gà A3','barn'),('B1','Ao cá B1','pond'),('B2','Ao cá B2','pond'),('C1','Chuồng dê C1','barn'),('K1','Kho vật tư','other'),('A4','Chuồng gà A4','barn')]}
        members['demo_manager'].areas.set(areas.values()); members['demo_manager_basic'].areas.set([areas[k] for k in ['A1','A2','A3','A4','K1']]); members['demo_employee'].areas.set([areas[k] for k in ['A1','A2','A3','A4','K1']]);members['demo_employee2'].areas.set([areas[k] for k in ['B1','B2','C1','K1']])
        offline=Membership.objects.create(farm=farm,display_name='Nhân viên thời vụ Lan',role='employee',job_title='Chăm sóc theo ca');offline.areas.add(areas['A1'])
        FarmLayout.objects.create(farm=farm,width=1200,height=720)
        for k,x,y in [('A1',.18,.22),('A2',.50,.22),('A3',.82,.22),('B1',.20,.62),('B2',.52,.62),('C1',.82,.62),('K1',.36,.83),('A4',.82,.83)]: LayoutPin.objects.create(area=areas[k],x=x,y=y,sex='mixed' if k=='A2' else 'auto')
        today=timezone.localdate(); start=today-timedelta(days=90)
        species={n:Species.objects.get(farm=farm,name=n) for n in ['Gà','Cá','Dê']}
        breeds={n:Breed.objects.get(farm=farm,species=species[n],name=b) for n,b in [('Gà','Gà ri'),('Cá','Cá trê'),('Dê','Dê Bách Thảo')]}
        batches={}
        for code,name,area,animal,qty,days in [('GA-01','Gà thịt A1 · đang nuôi','A1','Gà',24000,34),('GA-02','Gà hậu bị A2 · đang nuôi','A2','Gà',8000,21),('CA-01','Cá trê B1 · đang nuôi','B1','Cá',45000,48),('DE-01','Dê sinh sản C1','C1','Dê',180,70),('GA-OLD','Gà thịt A3 · đã bán theo kg','A3','Gà',6000,89),('CA-OLD','Cá trê B2 · đã bán khoán','B2','Cá',12000,88)]:
            batches[code]=Batch.objects.create(farm=farm,code=code,name=name,area=areas[area],species=species[animal],breed=breeds[animal],initial_quantity=qty,start_date=today-timedelta(days=days))
        cats={(c.kind,c.name):c for c in FinanceCategory.objects.filter(farm=farm)}
        def op(kind,area=None,batch=None,actor=None,approved=True,draft=False,days=0,**kw):
            actor=actor or owner; obj=Operation(farm=farm,area=area or batch.area,batch=batch,kind=kind,date=today-timedelta(days=days),created_by=actor,**kw)
            obj=submit_operation(obj,actor,submit=not draft)
            return review_operation(obj,owner,'approve','Đối chiếu dữ liệu demo') if approved else obj
        items={}
        for code,name,cat,unit,qty,price in [('CAM','Cám gà','feed','kg',50000,11500),('CA','Thức ăn cá','feed','kg',26000,14200),('DE','Cỏ khô','feed','kg',4000,3200),('THUOC','Thuốc thú y','medicine','chai',200,92000),('VIT','Vitamin tổng hợp','medicine','lọ',150,65000),('BAO','Bao đựng thức ăn','supply','bao',1200,4500),('TRau','Trấu lót chuồng','supply','tấn',30,850000)]:
            item=InventoryItem.objects.create(farm=farm,area=areas['K1'],code=code,name=name,category=cat,unit=unit,min_quantity=10,note='Dự trữ và cấp phát theo thực tế.');items[code]=item
            op('stock_in',area=areas['K1'],item=item,quantity=qty,unit_price=price,auto_finance=True,days=60,description='Nhập dự trữ đầu kỳ')
        # Ghi chăm sóc từ phiếu xuất kho, có công việc và người ghi; không trừ kho hai lần.
        def care(batch,code,qty,actor,days,title,assignees,kind='feeding',done=True):
            d=today-timedelta(days=days);task=CareTask.objects.create(farm=farm,batch=batch,date=d,title=title,created_by=owner)
            task.assignees.set(assignees)
            op('stock_out',batch=batch,item=items[code],quantity=qty,care_kind=kind,task=task,actor=actor,days=days,description=title,care_at=timezone.make_aware(datetime.combine(d,time(7,30))))
            if done: task.completed_at=timezone.now();task.save(update_fields=['completed_at'])
            return task
        care(batches['GA-01'],'CAM',750,employee,0,'Cho ăn buổi sáng A1',[members['demo_employee'],offline])
        care(batches['GA-02'],'THUOC',4,employee,1,'Dùng thuốc theo hướng dẫn A2',[members['demo_employee'],members['demo_manager']],kind='medicine')
        care(batches['CA-01'],'CA',600,users['demo_employee2'],0,'Cho cá ăn buổi sáng',[members['demo_employee2']])
        care(batches['DE-01'],'DE',60,users['demo_employee2'],1,'Cho dê ăn',[members['demo_employee2']])
        care(batches['GA-OLD'],'CAM',4500,employee,52,'Ghi lượng cám cả giai đoạn A3',[members['demo_employee']])
        care(batches['CA-OLD'],'CA',3800,users['demo_employee2'],45,'Ghi lượng thức ăn vụ cá B2',[members['demo_employee2']])
        task=CareTask.objects.create(farm=farm,batch=batches['GA-01'],date=today,title='Vệ sinh chuồng và kiểm tra máng nước buổi chiều',created_by=owner)
        task.assignees.set([members['demo_owner'],members['demo_manager_basic'],members['demo_employee']])
        log=CareLog(farm=farm,batch=batches['GA-01'],kind='cleaning',note='Đã vệ sinh dãy 1.',task=task,created_by=employee);save_care(log,employee)
        for code,days,q in [('GA-OLD',65,40),('GA-01',2,125),('CA-OLD',55,100),('CA-01',3,220)]: op('loss',batch=batches[code],quantity=q,estimated=True,actor=owner,days=days,description='Hao hụt ước tính sau kiểm tra')
        for code,days,q in [('GA-01',25,1000),('GA-OLD',75,500)]: op('animal_in',batch=batches[code],quantity=q,unit_price=13000,days=days,description='Nhập bổ sung giống')
        op('transfer',batch=batches['GA-01'],target_area=areas['A4'],quantity=2500,estimated=True,days=1,description='Chuyển một phần đàn sang A4')
        op('transfer',batch=batches['GA-OLD'],target_area=areas['A2'],target_batch=batches['GA-02'],quantity=200,estimated=True,days=15,description='Chuyển gà cùng giống sang A2')
        for code,title,qty in [('GA-01','Theo dõi gà có dấu hiệu yếu',70),('GA-OLD','Kiểm tra hô hấp trong lứa cũ',30),('CA-01','Theo dõi chất lượng nước',None),('CA-OLD','Kiểm tra cá nổi đầu trước thu hoạch',120)]:
            b=batches[code]; i=Incident.objects.create(farm=farm,area=b.area,batch=b,title=title,affected_quantity=qty,description='Tình huống demo; kiểm tra và ghi kết quả.',severity='medium',created_by=owner,status='resolved' if code.endswith('OLD') else 'open',resolution='Đã xử lý và theo dõi ổn định.' if code.endswith('OLD') else '')
            if code.endswith('OLD'): Incident.objects.filter(pk=i.pk).update(created_at=timezone.now()-timedelta(days=16))
        for code,days in [('GA-OLD',70),('CA-OLD',75),('GA-01',10)]: op('expense',batch=batches[code],category=cats['expense','Con giống'],amount=24000000,days=days,description='Chi phí giống đã ghi nhận',production_cost=True)
        for code,days,method,amount,unit,bill,price in [('GA-OLD',10,'unit_price',0,'kg',Decimal('13250'),57000),('CA-OLD',7,'fixed',358000000,'lô',None,0)]:
            b=batches[code];b.refresh_from_db();op('animal_out',batch=b,quantity=b.current_quantity,sale_method=method,unit=unit,billing_quantity=bill,unit_price=price,amount=amount,auto_finance=True,estimated=True,days=days,description='Xuất hết đàn · '+('bán khoán' if method=='fixed' else 'cân kg'))
        op('animal_out',batch=batches['GA-02'],quantity=500,unit='con',billing_quantity=500,unit_price=92000,auto_finance=True,days=0,description='Bán một phần đàn')
        for code,qty in [('BAO',20),('VIT',5),('TRau',2)]:op('stock_out',area=areas['K1'],item=items[code],quantity=qty,description='Xuất vật tư phục vụ vận hành')
        op('stock_in',area=areas['K1'],item=items['CAM'],quantity=5000,unit_price=11700,auto_finance=True,days=2,description='Nhập bổ sung cám')
        items['BAO'].refresh_from_db();op('stock_count',area=areas['K1'],item=items['BAO'],quantity=items['BAO'].quantity-3,description='Kiểm kê: chênh lệch 3 bao')
        for unit,q,p in [('bao',12,18000),('chai',4,70000),('lọ',6,35000),('kg',45,24000),('tấn',2,800000)]:op('expense',area=areas['A1'],category=cats['expense','Chi khác'],unit=unit,quantity=q,unit_price=p,amount=q*p,description='Chi dịch vụ / vật dụng '+unit)
        op('income',area=areas['A1'],category=cats['income','Bán sản phẩm'],unit='quả',quantity=2000,unit_price=2200,amount=4400000,description='Bán trứng')
        op('loss',batch=batches['GA-01'],quantity=25,estimated=True,actor=employee,approved=False,description='Nhân viên báo hao hụt, cần duyệt')
        op('stock_out',batch=batches['GA-02'],item=items['CAM'],quantity=120,actor=employee,approved=False,description='Cần duyệt xuất kho ca chiều')
        op('loss',batch=batches['GA-02'],quantity=3,actor=users['demo_manager_basic'],approved=False,draft=True,description='Nháp chờ kiểm tra')
        # Previous month paid, current month calculated but unpaid; no future attendance.
        current=today.replace(day=1); prev=(current-timedelta(days=1)).replace(day=1)
        for idx,m in enumerate([members['demo_manager'],members['demo_manager_basic'],members['demo_employee'],members['demo_employee2'],offline]):
            for month,end in [(prev,current-timedelta(days=1)),(current,today)]:
                for offset in range((end-month).days+1):
                    day=month+timedelta(days=offset)
                    if day.weekday()==6: status='leave'
                    elif offset%13==4:status='half'
                    elif offset%17==5:status='absent'
                    else:status='full'
                    Attendance.objects.create(farm=farm,member=m,date=day,status=status,overtime=Decimal('1.5') if status=='full' and offset%5==0 else 0,updated_by=owner)
                p=Payroll(farm=farm,member=m,month=month,area=areas['A1'] if idx!=3 else areas['B1'],method='monthly' if idx<2 else 'daily',rate=9000000 if idx<2 else 260000,standard_days=26,overtime_rate=45000,bonus=300000,allowance=200000,advance=150000,deduction=50000)
                totals(p);p.save()
                if month==prev and p.net:
                    p.payment=op('expense',area=p.area,category=cats['expense','Nhân công'],amount=p.net,description=f'Trả lương {m} · {month:%m/%Y}',counterparty=str(m),production_cost=False)
                    p.paid_at=timezone.now();p.save()
        audit(farm,owner,'Tạo dữ liệu demo V11',farm)
        self.stdout.write(self.style.SUCCESS('Đã tạo trang trại demo V11.'))
        for username,_,role,_ in ACCOUNTS:
            self.stdout.write(f'{username} ({role})' if getattr(settings, 'FARM360_PROXY_SECRET', None) else f'{username}: {password} ({role})')
