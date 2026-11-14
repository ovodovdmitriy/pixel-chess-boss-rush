import os
import json
import time
import pika

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://chess:chess@rabbitmq:5672/")
QUEUE = "chess_events"

def handle_event(ch, method, properties, body):
    try:
        event = json.loads(body)
        etype = event.get("type", "unknown")
        payload = event.get("payload", {})
        ts = event.get("ts", time.time())
        print(f"[worker] event={etype} payload={payload} ts={ts}")

        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception as e:
        print(f"[worker] failed to process message: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)

def main():
    params = pika.URLParameters(RABBITMQ_URL)
    connection = pika.BlockingConnection(params)
    channel = connection.channel()

    channel.queue_declare(queue=QUEUE, durable=True)

    channel.basic_qos(prefetch_count=1)

    channel.basic_consume(
        queue=QUEUE,
        on_message_callback=handle_event,
        auto_ack=False, 
    )

    print("[worker] waiting for messages...")
    channel.start_consuming()

if __name__ == "__main__":
    main()