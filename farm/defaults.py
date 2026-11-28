"""Starting catalog only for newly created farms; no sample animals or balances."""
from .models import Species, Breed, FinanceCategory


def seed_defaults(farm):
    from .views import add_default_fields
    for name, group, breeds in [
        ('Gà','poultry',('Gà ri','Gà Lương Phượng','Gà Đông Tảo','Gà công nghiệp')),
        ('Vịt','poultry',('Vịt cỏ','Vịt bầu','Vịt Super M')),
        ('Ngan','poultry',('Ngan Pháp','Ngan nội')),
        ('Lợn','livestock',('Landrace','Yorkshire','Duroc')),
        ('Dê','livestock',('Dê Bách Thảo','Dê Boer','Dê cỏ')),
        ('Bò','livestock',('Bò lai Sind','Bò Brahman')),
        ('Cá','aquatic',('Cá trê','Cá rô phi','Cá chép'))]:
        species, created=Species.objects.get_or_create(farm=farm,name=name,defaults={'category':group,'unit':'con'})
        if created: add_default_fields(species)
        for breed in breeds:
            Breed.objects.get_or_create(farm=farm,species=species,name=breed)
    for kind, names in [('income',('Xuất bán vật nuôi','Bán sản phẩm','Thu khác')),('expense',('Mua vật tư','Con giống','Thức ăn','Thuốc thú y','Nhân công','Điện nước','Chi khác'))]:
        for name in names: FinanceCategory.objects.get_or_create(farm=farm,kind=kind,name=name)
