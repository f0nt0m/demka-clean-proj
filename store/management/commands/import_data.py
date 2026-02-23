"""
Команда импорта данных из Excel-файлов.
Использование: python manage.py import_data --path /path/to/import/folder
"""
import os
import shutil
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.hashers import make_password

try:
    import openpyxl
except ImportError:
    openpyxl = None


class Command(BaseCommand):
    help = 'Импорт данных из Excel-файлов (Tovar, user_import, Заказ_import, Пункты выдачи)'
    
    def add_arguments(self, parser):
        parser.add_argument(
            '--path',
            type=str,
            default='.',
            help='Путь к папке с Excel-файлами'
        )
        parser.add_argument(
            '--images-path',
            type=str,
            default='.',
            help='Путь к папке с изображениями товаров'
        )
    
    def handle(self, *args, **options):
        if openpyxl is None:
            raise CommandError('Установите openpyxl: pip install openpyxl')
        
        from store.models import (
            Role, User, Category, Manufacturer, Supplier,
            Product, DeliveryPoint, Order
        )
        
        import_path = options['path']
        images_path = options.get('images_path', import_path)
        
        self.stdout.write('=== Импорт данных из Excel ===')
        
        # 1. Создаём роли
        self._create_roles()
        
        # 2. Импортируем пункты выдачи
        dp_file = os.path.join(import_path, 'Пункты выдачи_import.xlsx')
        if os.path.exists(dp_file):
            self._import_delivery_points(dp_file)
        
        # 3. Импортируем товары
        products_file = os.path.join(import_path, 'Tovar.xlsx')
        if os.path.exists(products_file):
            self._import_products(products_file, images_path)
        
        # 4. Импортируем пользователей
        users_file = os.path.join(import_path, 'user_import.xlsx')
        if os.path.exists(users_file):
            self._import_users(users_file)
        
        # 5. Импортируем заказы
        orders_file = os.path.join(import_path, 'Заказ_import.xlsx')
        if os.path.exists(orders_file):
            self._import_orders(orders_file)
        
        self.stdout.write(self.style.SUCCESS('Импорт завершён успешно!'))
    
    def _create_roles(self):
        from store.models import Role
        roles_data = [
            (Role.CLIENT, 'Авторизованный клиент'),
            (Role.MANAGER, 'Менеджер'),
            (Role.ADMIN, 'Администратор'),
        ]
        for role_name, _ in roles_data:
            role, created = Role.objects.get_or_create(name=role_name)
            if created:
                self.stdout.write(f'  + Роль: {role.get_name_display()}')
    
    def _import_delivery_points(self, filepath):
        from store.models import DeliveryPoint
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
        count = 0
        for row in ws.iter_rows(min_row=1, values_only=True):
            if row[0]:
                address = str(row[0]).strip()
                if address:
                    DeliveryPoint.objects.get_or_create(address=address)
                    count += 1
        self.stdout.write(f'  Пункты выдачи: {count} записей')
    
    def _import_products(self, filepath, images_path):
        from store.models import Category, Manufacturer, Supplier, Product
        from django.conf import settings
        import shutil
        
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
        
        # Определяем заголовки
        headers = [str(cell.value).strip() if cell.value else '' for cell in ws[1]]
        
        count = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row[0]:
                continue
            
            row_data = dict(zip(headers, row))
            
            # Получаем или создаём связанные объекты
            category, _ = Category.objects.get_or_create(
                name=str(row_data.get('Категория товара', 'Без категории')).strip()
            )
            manufacturer, _ = Manufacturer.objects.get_or_create(
                name=str(row_data.get('Производитель', 'Неизвестен')).strip()
            )
            supplier, _ = Supplier.objects.get_or_create(
                name=str(row_data.get('Поставщик', 'Неизвестен')).strip()
            )
            
            # Обрабатываем скидку
            discount_raw = row_data.get('Действующая скидка', 0) or 0
            try:
                # Убираем символ % если есть
                discount = float(str(discount_raw).replace('%', '').strip())
            except (ValueError, TypeError):
                discount = 0.0
            
            # Обрабатываем цену
            try:
                price = float(str(row_data.get('Цена', 0)).replace(',', '.'))
            except (ValueError, TypeError):
                price = 0.0
            
            # Обрабатываем количество
            try:
                stock = int(row_data.get('Кол-во на складе', 0) or 0)
            except (ValueError, TypeError):
                stock = 0
            
            article = str(row_data.get('Артикул', '')).strip()
            
            # Создаём или обновляем товар
            product, created = Product.objects.update_or_create(
                article=article,
                defaults={
                    'name': str(row_data.get('Наименование товара', '')).strip(),
                    'unit': str(row_data.get('Единица измерения', 'пара')).strip(),
                    'price': price,
                    'supplier': supplier,
                    'manufacturer': manufacturer,
                    'category': category,
                    'discount': discount,
                    'stock': stock,
                    'description': str(row_data.get('Описание товара', '') or '').strip(),
                }
            )
            
            # Обрабатываем изображение
            photo_name = str(row_data.get('Фото', '') or '').strip()
            if photo_name and not product.image:
                # Ищем файл в папке с изображениями
                src_path = os.path.join(images_path, photo_name)
                if os.path.exists(src_path):
                    from django.conf import settings
                    dest_dir = os.path.join(settings.MEDIA_ROOT, 'products')
                    os.makedirs(dest_dir, exist_ok=True)
                    dest_path = os.path.join(dest_dir, photo_name)
                    shutil.copy2(src_path, dest_path)
                    product.image = f'products/{photo_name}'
                    product.save()
            
            count += 1
        
        self.stdout.write(f'  Товары: {count} записей')
    
    def _import_users(self, filepath):
        from store.models import Role, User
        
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
        headers = [str(cell.value).strip() if cell.value else '' for cell in ws[1]]
        
        # Маппинг ролей из Excel в наш формат
        role_map = {
            'Администратор': Role.ADMIN,
            'Менеджер': Role.MANAGER,
            'Авторизованный клиент': Role.CLIENT,
        }
        
        count = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row[0]:
                continue
            
            row_data = dict(zip(headers, row))
            role_name_excel = str(row_data.get('Роль сотрудника', '')).strip()
            role_key = role_map.get(role_name_excel, Role.CLIENT)
            
            try:
                role = Role.objects.get(name=role_key)
            except Role.DoesNotExist:
                continue
            
            username = str(row_data.get('Логин', '')).strip()
            password = str(row_data.get('Пароль', '')).strip()
            full_name = str(row_data.get('ФИО', '')).strip()
            
            if not username:
                continue
            
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    'full_name': full_name,
                    'role': role,
                    'password': make_password(password),
                }
            )
            count += 1
        
        self.stdout.write(f'  Пользователи: {count} записей')
    
    def _import_orders(self, filepath):
        from store.models import Order, DeliveryPoint
        
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
        headers = [str(cell.value).strip() if cell.value else '' for cell in ws[1]]
        
        status_map = {
            'Завершен': Order.STATUS_COMPLETED,
            'Новый': Order.STATUS_NEW,
            'Отменен': Order.STATUS_CANCELLED,
        }
        
        count = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row[0]:
                continue
            
            row_data = dict(zip(headers, row))
            
            try:
                number = int(row_data.get('Номер заказа', 0))
            except (ValueError, TypeError):
                continue
            
            # Ищем пункт выдачи
            dp_address = str(row_data.get('Адрес пункта выдачи', '') or '').strip()
            delivery_point = None
            if dp_address:
                delivery_point = DeliveryPoint.objects.filter(
                    address__icontains=dp_address[:30]
                ).first()
            
            # Дата заказа — осторожно: в данных может быть несуществующая дата (30.02.2025!)
            order_date = row_data.get('Дата заказа')
            if isinstance(order_date, str):
                try:
                    order_date = datetime.strptime(order_date, '%d.%m.%Y').date()
                except ValueError:
                    self.stdout.write(
                        self.style.WARNING(
                            f'  ⚠ Заказ №{number}: невалидная дата заказа "{order_date}" — '
                            f'заменена на сегодняшнюю. Это ошибка в исходных данных.'
                        )
                    )
                    order_date = None
            elif hasattr(order_date, 'date'):
                order_date = order_date.date()

            # Дата доставки
            delivery_date = row_data.get('Дата доставки')
            if isinstance(delivery_date, str):
                try:
                    delivery_date = datetime.strptime(delivery_date, '%d.%m.%Y').date()
                except ValueError:
                    self.stdout.write(
                        self.style.WARNING(
                            f'  ⚠ Заказ №{number}: невалидная дата доставки "{delivery_date}" — пропущена.'
                        )
                    )
                    delivery_date = None
            elif hasattr(delivery_date, 'date'):
                delivery_date = delivery_date.date()
            
            status_raw = str(row_data.get('Статус заказа', 'Новый')).strip()
            status = status_map.get(status_raw, Order.STATUS_NEW)
            
            Order.objects.get_or_create(
                number=number,
                defaults={
                    'article': str(row_data.get('Артикул заказа', '') or '').strip(),
                    'order_date': order_date or datetime.now().date(),
                    'delivery_date': delivery_date,
                    'delivery_point': delivery_point,
                    'client_name': str(row_data.get('ФИО авторизированного клиента', '') or '').strip(),
                    'pickup_code': str(row_data.get('Код для получения', '') or '').strip(),
                    'status': status,
                }
            )
            count += 1
        
        self.stdout.write(f'  Заказы: {count} записей')
