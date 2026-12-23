"""A small practice change for review."""


def discount(price, member=None):
    if member == None:
        return price
    return price * 0.9 if member else price
