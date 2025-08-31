from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from .models import Order, OrderProduct
from .serializers import OrderSerializer, OrderProductSerializer
from .service_order import validate_order_data, publish_order_created, publish_stock_updated
import requests


class OrderListCreate(generics.ListCreateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        # Validation des données avant création
        validation_result = validate_order_data(request.data)
        
        if not validation_result['valid']:
            return Response({
                'message': 'Erreurs de validation',
                'errors': validation_result['errors']
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Création de la commande avec le montant calculé
        order_data = request.data.copy()
        order_data['total_amount'] = validation_result['total_amount']
        
        serializer = self.get_serializer(data=order_data)
        serializer.is_valid(raise_exception=True)
        order = serializer.save()
        
        # Mise à jour du stock via l'API Produits
        for order_product in order.products.all():
            try:
                product_response = requests.get(f"http://product:8000/api/products/{order_product.product_id}/")
                if product_response.status_code == 200:
                    current_stock = product_response.json()['stock']
                    new_stock = current_stock - order_product.quantity
                    
                    # Mise à jour du stock
                    update_response = requests.patch(
                        f"http://product:8000/api/products/{order_product.product_id}/",
                        json={'stock': new_stock}
                    )
                    
                    if update_response.status_code == 200:
                        publish_stock_updated(order_product.product_id, new_stock)
                        print(f"✅ Stock mis à jour pour le produit {order_product.product_id}: {current_stock} → {new_stock}")
                    else:
                        print(f"❌ Erreur lors de la mise à jour du stock pour le produit {order_product.product_id}")
                        
            except Exception as e:
                print(f"❌ Erreur lors de la mise à jour du stock: {e}")
        
        # Publication de l'événement de création de commande
        products_data = [{'product_id': p.product_id, 'quantity': p.quantity} for p in order.products.all()]
        publish_order_created(order.id, order.customer_id, products_data)
        
        return Response({
            'message': 'Commande créée avec succès',
            'order': serializer.data,
            'validation': {
                'total_amount': validation_result['total_amount'],
                'products_count': len(validation_result['validated_products'])
            }
        }, status=status.HTTP_201_CREATED)


class OrderRetrieveUpdateDestroy(generics.RetrieveUpdateDestroyAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]


class OrderProductListCreate(generics.ListCreateAPIView):
    queryset = OrderProduct.objects.all()
    serializer_class = OrderProductSerializer
    permission_classes = [IsAuthenticated]


class OrderProductRetrieveUpdateDestroy(generics.RetrieveUpdateDestroyAPIView):
    queryset = OrderProduct.objects.all()
    serializer_class = OrderProductSerializer
    permission_classes = [IsAuthenticated]


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_orders_by_customer(request, customer_id):
    """Récupère toutes les commandes d'un client"""
    try:
        # Vérification que le client existe
        client_response = requests.get(f"http://client:8000/api/clients/{customer_id}/")
        if client_response.status_code != 200:
            return Response({
                'message': f'Client {customer_id} non trouvé'
            }, status=status.HTTP_404_NOT_FOUND)
        
        orders = Order.objects.filter(customer_id=customer_id)
        serializer = OrderSerializer(orders, many=True)
        
        return Response({
            'customer': client_response.json(),
            'orders': serializer.data,
            'total_orders': len(orders)
        }, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response({
            'message': f'Erreur lors de la récupération des commandes: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_order_details(request, order_id):
    """Récupère les détails d'une commande avec les informations des produits"""
    try:
        order = Order.objects.get(id=order_id)
        order_serializer = OrderSerializer(order)
        
        # Récupération des détails des produits
        products_details = []
        for order_product in order.products.all():
            try:
                product_response = requests.get(f"http://product:8000/api/products/{order_product.product_id}/")
                if product_response.status_code == 200:
                    product_data = product_response.json()
                    products_details.append({
                        'product_id': order_product.product_id,
                        'quantity': order_product.quantity,
                        'product_name': product_data.get('name'),
                        'product_price': product_data.get('price'),
                        'total_price': product_data.get('price') * order_product.quantity
                    })
                else:
                    products_details.append({
                        'product_id': order_product.product_id,
                        'quantity': order_product.quantity,
                        'product_name': 'Produit non trouvé',
                        'product_price': 0,
                        'total_price': 0
                    })
            except Exception as e:
                print(f"❌ Erreur lors de la récupération du produit {order_product.product_id}: {e}")
                products_details.append({
                    'product_id': order_product.product_id,
                    'quantity': order_product.quantity,
                    'product_name': 'Erreur de récupération',
                    'product_price': 0,
                    'total_price': 0
                })
        
        return Response({
            'order': order_serializer.data,
            'products': products_details
        }, status=status.HTTP_200_OK)
        
    except Order.DoesNotExist:
        return Response({
            'message': f'Commande {order_id} non trouvée'
        }, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({
            'message': f'Erreur lors de la récupération de la commande: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
