def add_to_cart(item, cart=None):
    if cart is None:
        cart = []
    cart.append(item)
    return cart


def read_quantity(text):
    try:
        return int(text)
    except ValueError:
        return 0
