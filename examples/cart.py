def add_to_cart(item, cart=[]):
    cart.append(item)
    return cart


def read_quantity(text):
    try:
        return int(text)
    except:
        return 0
