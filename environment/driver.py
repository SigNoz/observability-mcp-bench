"""One scripted checkout, run inside the load generator's container through Locust's own task.

The actuator pipes this file to `python -` in that container, with the checkout as JSON in
argv[1], and reads one JSON line of results from stdout. Running the locustfile's own setup and
`checkout` task gives the driver's spans and logs the same names, attributes, resource, baggage
and User-Agent as any new Locust user's; only the values it's given set it apart.
"""
import copy
import json
import logging
import os
import random
import runpy
import sys
import traceback
import uuid

LOCUSTFILE = '/usr/src/app/locustfile.py'


class StartupLog(logging.Filter):
    # Locust logs this once when it starts; a driver run isn't a Locust start.
    def filter(self, record):
        return not record.getMessage().startswith('Instrumentation complete')


def main():
    action = json.loads(sys.argv[1])
    # The SDK would export its metrics every 10 seconds, adding a second process's series under
    # the load generator's resource; with no interval reached and no exit hooks, it never does.
    os.environ['OTEL_METRIC_EXPORT_INTERVAL'] = str(24 * 3600 * 1000)
    root = logging.getLogger()
    startup = StartupLog()
    root.addFilter(startup)
    upstream = runpy.run_path(LOCUSTFILE)
    root.removeFilter(startup)

    from locust.env import Environment
    from opentelemetry import trace
    from opentelemetry._logs import get_logger_provider
    from opentelemetry.sdk.trace import SpanProcessor

    found = {}

    class Recorder(SpanProcessor):
        def on_end(self, span):
            if span.name == 'user_checkout_single':
                found['trace_id'] = format(span.context.trace_id, '032x')

    trace.get_tracer_provider().add_span_processor(Recorder())

    # The task draws a new user ID, a random person and a random product; pin what was asked.
    new_user = uuid.uuid1

    def recorded_user(*args, **kwargs):
        value = new_user(*args, **kwargs)
        found['user_id'] = str(value)
        return value

    uuid.uuid1 = recorded_user
    person = copy.deepcopy(random.choice(upstream['people']))
    if action.get('currency'):
        person['userCurrency'] = action['currency']
    if action.get('address'):
        address = action['address']
        person['address'] = {
            'streetAddress': address['street_address'],
            'zipCode': address['zip_code'],
            'city': address['city'],
            'state': address['state'],
            'country': address['country'],
        }
    if action.get('card'):
        card = action['card']
        person['creditCard'] = {
            'creditCardNumber': card['number'],
            'creditCardExpirationMonth': card['expiration_month'],
            'creditCardExpirationYear': card['expiration_year'],
            'creditCardCvv': card['cvv'],
        }
    upstream['people'][:] = [person]
    if action.get('product'):
        upstream['products'][:] = [action['product']]

    def on_request(name, response=None, **_):
        if name == '/api/checkout' and response is not None:
            found['status'] = response.status_code
            try:
                body = response.json()
            except ValueError:
                return
            found['order_id'] = body.get('orderId')
            found['error_code'] = body.get('code')
            found['shipping_tracking_id'] = body.get('shippingTrackingId')
            found['shipping_cost'] = body.get('shippingCost')

    user_class = upstream['WebsiteUser']
    user_class.host = os.environ['LOCUST_HOST']
    environment = Environment(user_classes=[user_class], host=user_class.host)
    environment.events.request.add_listener(on_request)
    user = user_class(environment)
    user.on_start()
    user.checkout()

    trace.get_tracer_provider().force_flush()
    get_logger_provider().force_flush()
    print(json.dumps(found), flush=True)


if __name__ == '__main__':
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    os._exit(0)  # skips the exit hook that would flush metrics
