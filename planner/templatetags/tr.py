from django import template

from .. import languages

register = template.Library()


@register.simple_tag(name="tr")
def translate(text, /, **values):
    return languages.tr(text, **values)
