from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse

from .models import Product, Order, Supplier, User, Role, DeliveryPoint
from .forms import LoginForm, ProductForm, OrderForm


# ──────────────────────────────────────────────
# ВХОД / ВЫХОД
# ──────────────────────────────────────────────

def login_view(request):
    """Страница входа. Первый экран приложения (требование задания)."""
    if request.user.is_authenticated:
        return redirect('product_list')

    form = LoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect('product_list')

    return render(request, 'store/login.html', {'form': form})


def guest_login_view(request):
    """Войти как гость — без пароля (требование задания)."""
    # Ищем пользователя-гостя или создаём временную сессию без реального пользователя
    # Используем пользователя с именем 'guest' если он есть, иначе создаём на лету
    guest_user, created = User.objects.get_or_create(
        username='guest',
        defaults={
            'full_name': 'Гость',
            'is_active': True,
        }
    )
    if created:
        guest_user.set_unusable_password()
        guest_user.save()

    login(request, guest_user, backend='django.contrib.auth.backends.ModelBackend')
    return redirect('product_list')


def logout_view(request):
    """Выход из системы."""
    logout(request)
    return redirect('login')


# ──────────────────────────────────────────────
# ТОВАРЫ
# ──────────────────────────────────────────────

@login_required
def product_list(request):
    """
    Главная страница — список товаров.
    Поиск, фильтр по поставщику, сортировка по остатку.
    Доступно всем авторизованным.
    """
    products = Product.objects.select_related('category', 'manufacturer', 'supplier').all()
    suppliers = Supplier.objects.all()

    # Поиск в реальном времени (JS отправляет GET-параметр q)
    query = request.GET.get('q', '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query) |
            Q(article__icontains=query) |
            Q(description__icontains=query)
        )

    # Фильтр по поставщику
    supplier_id = request.GET.get('supplier', '')
    if supplier_id:
        products = products.filter(supplier_id=supplier_id)

    # Сортировка по остатку
    sort = request.GET.get('sort', '')
    if sort == 'stock_asc':
        products = products.order_by('stock')
    elif sort == 'stock_desc':
        products = products.order_by('-stock')
    else:
        products = products.order_by('name')

    context = {
        'products': products,
        'suppliers': suppliers,
        'query': query,
        'selected_supplier': supplier_id,
        'sort': sort,
    }
    return render(request, 'store/product_list.html', context)


@login_required
def product_add(request):
    """Добавить товар. Только администратор."""
    if not request.user.can_edit_products():
        messages.error(request, 'Доступ запрещён. Только администратор может добавлять товары.')
        return redirect('product_list')

    form = ProductForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Товар успешно добавлен.')
        return redirect('product_list')

    return render(request, 'store/product_form.html', {
        'form': form,
        'title': 'Добавить товар',
        'is_edit': False,
    })


@login_required
def product_edit(request, pk):
    """Редактировать товар. Только администратор. ID — только чтение."""
    if not request.user.can_edit_products():
        messages.error(request, 'Доступ запрещён. Только администратор может редактировать товары.')
        return redirect('product_list')

    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)

    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Товар «{product.name}» обновлён.')
        return redirect('product_list')

    # Поля только-чтение при редактировании
    form.fields['article'].widget.attrs['readonly'] = True

    return render(request, 'store/product_form.html', {
        'form': form,
        'title': f'Редактировать: {product.name}',
        'product': product,
        'is_edit': True,
    })


@login_required
def product_delete(request, pk):
    """
    Удалить товар. Только администратор.
    Нельзя удалить, если товар есть в заказах (показываем ошибку).
    """
    if not request.user.can_edit_products():
        messages.error(request, 'Доступ запрещён.')
        return redirect('product_list')

    product = get_object_or_404(Product, pk=pk)

    # Проверяем, есть ли заказы с этим артикулом
    orders_count = Order.objects.filter(article=product.article).count()
    if orders_count > 0:
        messages.error(
            request,
            f'Нельзя удалить товар «{product.name}»: он используется в {orders_count} заказ(ах).'
        )
        return redirect('product_list')

    if request.method == 'POST':
        name = product.name
        product.delete()
        messages.success(request, f'Товар «{name}» удалён.')
        return redirect('product_list')

    return render(request, 'store/product_confirm_delete.html', {'product': product})


# ──────────────────────────────────────────────
# ЗАКАЗЫ
# ──────────────────────────────────────────────

@login_required
def order_list(request):
    """
    Список заказов. Доступен менеджеру и администратору.
    """
    if not request.user.can_view_orders():
        messages.error(request, 'Доступ запрещён.')
        return redirect('product_list')

    orders = Order.objects.select_related('delivery_point', 'client').all()

    # Поиск по номеру или ФИО клиента
    query = request.GET.get('q', '').strip()
    if query:
        orders = orders.filter(
            Q(client_name__icontains=query) |
            Q(number__icontains=query) |
            Q(article__icontains=query)
        )

    return render(request, 'store/order_list.html', {
        'orders': orders,
        'query': query,
    })


@login_required
def order_edit(request, pk):
    """Редактировать заказ. Только администратор."""
    if not request.user.can_edit_orders():
        messages.error(request, 'Доступ запрещён. Только администратор может редактировать заказы.')
        return redirect('order_list')

    order = get_object_or_404(Order, pk=pk)
    form = OrderForm(request.POST or None, instance=order)

    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Заказ №{order.number} обновлён.')
        return redirect('order_list')

    # Номер заказа только-чтение
    form.fields['number'].widget.attrs['readonly'] = True

    return render(request, 'store/order_form.html', {
        'form': form,
        'order': order,
        'title': f'Редактировать заказ №{order.number}',
    })


@login_required
def order_delete(request, pk):
    """Удалить заказ. Только администратор."""
    if not request.user.can_edit_orders():
        messages.error(request, 'Доступ запрещён.')
        return redirect('order_list')

    order = get_object_or_404(Order, pk=pk)

    if request.method == 'POST':
        num = order.number
        order.delete()
        messages.success(request, f'Заказ №{num} удалён.')
        return redirect('order_list')

    return render(request, 'store/order_confirm_delete.html', {'order': order})
