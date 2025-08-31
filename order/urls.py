from django.urls import path
from .views import (
    OrderListCreate, OrderRetrieveUpdateDestroy,
    OrderProductListCreate, OrderProductRetrieveUpdateDestroy,
    get_orders_by_customer, get_order_details
)

urlpatterns = [
    # Routes CRUD standard
    path('orders/', OrderListCreate.as_view(), name='order-list-create'),
    path('orders/<int:pk>/', OrderRetrieveUpdateDestroy.as_view(), name='order-detail'),
    
    # Routes pour les produits de commande
    path('order-products/', OrderProductListCreate.as_view(), name='order-product-list-create'),
    path('order-products/<int:pk>/', OrderProductRetrieveUpdateDestroy.as_view(), name='order-product-detail'),
    
    # Routes pour la communication inter-services
    path('orders/customer/<str:customer_id>/', get_orders_by_customer, name='customer-orders'),
    path('orders/<int:order_id>/details/', get_order_details, name='order-details'),
]
