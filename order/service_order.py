import json
import pika
import threading
import time
import requests
from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from .middleware import track_rabbitmq_message, track_api_call


def validate_product_exists(product_id):
    """Vérifie si un produit existe et a du stock disponible"""
    start_time = time.time()
    try:
        # Appel à l'API Produits
        response = requests.get(f"http://product:8000/api/products/{product_id}/")
        duration = time.time() - start_time
        
        # Tracking des métriques
        track_api_call('product', f'/api/products/{product_id}/', response.status_code, duration)
        
        print(f"🔍 Validation produit {product_id}: Status {response.status_code}")
        if response.status_code == 200:
            product_data = response.json()
            return {
                'exists': True,
                'stock': product_data.get('stock', 0),
                'product': product_data
            }
        return {'exists': False, 'stock': 0, 'product': None}
    except Exception as e:
        duration = time.time() - start_time
        track_api_call('product', f'/api/products/{product_id}/', 0, duration)
        print(f"❌ Erreur lors de la validation du produit {product_id}: {e}")
        return {'exists': False, 'stock': 0, 'product': None}


def validate_client_exists(client_id):
    """Vérifie si un client existe"""
    start_time = time.time()
    try:
        # Appel à l'API Clients
        response = requests.get(f"http://client:8000/api/clients/{client_id}/")
        duration = time.time() - start_time
        
        # Tracking des métriques
        track_api_call('client', f'/api/clients/{client_id}/', response.status_code, duration)
        
        print(f"🔍 Validation client {client_id}: Status {response.status_code}")
        if response.status_code == 200:
            return {'exists': True, 'client': response.json()}
        return {'exists': False, 'client': None}
    except Exception as e:
        duration = time.time() - start_time
        track_api_call('client', f'/api/clients/{client_id}/', 0, duration)
        print(f"❌ Erreur lors de la validation du client {client_id}: {e}")
        return {'exists': False, 'client': None}


def validate_order_data(order_data):
    """Valide les données de commande avant création"""
    errors = []
    
    # Validation du client
    client_validation = validate_client_exists(order_data.get('customer_id'))
    if not client_validation['exists']:
        errors.append(f"Client {order_data.get('customer_id')} n'existe pas")
    
    # Validation des produits
    products = order_data.get('products_create', [])
    if not products:
        errors.append("La commande doit contenir au moins un produit")
    
    validated_products = []
    total_amount = 0
    
    for product_item in products:
        product_id = product_item.get('product_id')
        quantity = product_item.get('quantity', 0)
        
        if not product_id or quantity <= 0:
            errors.append(f"Produit {product_id}: quantité invalide")
            continue
            
        product_validation = validate_product_exists(product_id)
        if not product_validation['exists']:
            errors.append(f"Produit {product_id} n'existe pas")
            continue
            
        if product_validation['stock'] < quantity:
            errors.append(f"Produit {product_id}: stock insuffisant (disponible: {product_validation['stock']}, demandé: {quantity})")
            continue
            
        # Calcul du montant
        product_price = float(product_validation['product']['price'])
        product_total = product_price * quantity
        total_amount += product_total
        
        validated_products.append({
            'product_id': product_id,
            'quantity': quantity,
            'unit_price': product_price,
            'total_price': product_total
        })
    
    return {
        'valid': len(errors) == 0,
        'errors': errors,
        'validated_products': validated_products,
        'total_amount': total_amount,
        'client': client_validation.get('client')
    }


def publish_order_created(order_id, customer_id, products):
    try:
        connection = pika.BlockingConnection(pika.ConnectionParameters('rabbitmq'))
        channel = connection.channel()
        channel.exchange_declare(exchange='service_exchange', exchange_type='topic', durable=True)

        message = {
            'order_id': order_id,
            'customer_id': customer_id,
            'products': products,
            'timestamp': time.time()
        }

        channel.basic_publish(
            exchange='service_exchange',
            routing_key='order.created',
            body=json.dumps(message)
        )
        
        # Tracking des métriques RabbitMQ
        track_rabbitmq_message('', 'service_exchange', 'order.created', 'publish')
        
        print(f"📤 Published order.created: {message}")
        connection.close()
    except Exception as e:
        print(f"❌ Failed to publish order.created: {e}")


def publish_stock_updated(product_id, new_stock):
    """Publie une mise à jour de stock"""
    try:
        connection = pika.BlockingConnection(pika.ConnectionParameters('rabbitmq'))
        channel = connection.channel()
        channel.exchange_declare(exchange='service_exchange', exchange_type='topic', durable=True)

        message = {
            'product_id': product_id,
            'new_stock': new_stock,
            'timestamp': time.time()
        }

        channel.basic_publish(
            exchange='service_exchange',
            routing_key='stock.updated',
            body=json.dumps(message)
        )
        
        # Tracking des métriques RabbitMQ
        track_rabbitmq_message('', 'service_exchange', 'stock.updated', 'publish')
        
        print(f"📤 Published stock.updated: {message}")
        connection.close()
    except Exception as e:
        print(f"❌ Failed to publish stock.updated: {e}")


def callback_products(ch, method, properties, body):
    print("📥 Message reçu depuis product_exchange :", body)
    
    # Tracking des métriques RabbitMQ
    track_rabbitmq_message('order_service_product_queue', 'product_exchange', 'product.list', 'consume')


def consume_products():
    while True:
        try:
            connection = pika.BlockingConnection(pika.ConnectionParameters('rabbitmq'))
            channel = connection.channel()
            channel.exchange_declare(exchange='product_exchange', exchange_type='topic', durable=True)
            channel.queue_declare(queue='order_service_product_queue', durable=True)
            channel.queue_bind(exchange='product_exchange', queue='order_service_product_queue', routing_key='product.list')

            channel.basic_consume(queue='order_service_product_queue', on_message_callback=callback_products, auto_ack=True)
            print("👂 Order écoute les messages 'product.list'...")
            channel.start_consuming()
        except Exception as e:
            print(f"❌ Erreur RabbitMQ (consume_products) : {e}")
            time.sleep(5)


def start_consumer_thread():
    thread = threading.Thread(target=consume_products, daemon=True)
    thread.start()
