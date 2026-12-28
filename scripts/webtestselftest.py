"""Self-test for the shared form-field helpers in _webtest.

Static, no board needed. Pins attribute-order independence and value decoding
so suites assert observed field properties, not template serialisation
(CODING_STANDARDS.md "Tests observe behaviour").
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import csrf, field_value, input_attrs


def main():
    html = '<input name="board_tagline" value="A &amp; B" maxlength="200">'
    check('field_value reads the field value', field_value(html, 'board_tagline') == 'A & B')
    check('input_attrs is attribute-order independent',
          input_attrs('<input maxlength="200" name="board_tagline" value="x">',
                      'board_tagline') == {'maxlength': '200', 'name': 'board_tagline', 'value': 'x'})
    check('missing fields return None',
          field_value(html, 'missing') is None and input_attrs(html, 'missing') is None)
    check('data-name does not masquerade as the field name',
          input_attrs('<input data-name="board_tagline" value="x">', 'board_tagline') is None)
    check('boolean attributes are recorded',
          'checked' in input_attrs('<input type="checkbox" name="ok" checked>', 'ok'))
    check('csrf uses the same order-independent lookup',
          csrf('<input value="tok" name="csrf">') == 'tok')
    finish()


if __name__ == '__main__':
    main()
