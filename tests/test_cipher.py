import pytest

from pytube import cipher
from pytube.exceptions import RegexMatchError


def test_map_functions():
    with pytest.raises(RegexMatchError):
        cipher.map_functions("asdf")


def test_get_initial_function_name_with_no_match_should_error():
    with pytest.raises(RegexMatchError):
        cipher.get_initial_function_name("asdf")


def test_get_transform_object_with_no_match_should_error():
    with pytest.raises(RegexMatchError):
        cipher.get_transform_object("asdf", var="lt")


def test_reverse():
    reversed_array = cipher.reverse([1, 2, 3, 4], None)
    assert reversed_array == [4, 3, 2, 1]


def test_splice():
    assert cipher.splice([1, 2, 3, 4], 2) == [3, 4]
    assert cipher.splice([1, 2, 3, 4], 1) == [2, 3, 4]


def test_throttling_reverse():
    a = [1, 2, 3, 4]
    cipher.throttling_reverse(a)
    assert a == [4, 3, 2, 1]


def test_throttling_push():
    a = [1, 2, 3, 4]
    cipher.throttling_push(a, 5)
    assert a == [1, 2, 3, 4, 5]


def test_throttling_unshift():
    a = [1, 2, 3, 4]
    cipher.throttling_unshift(a, 2)
    assert a == [3, 4, 1, 2]


def test_throttling_nested_splice():
    a = [1, 2, 3, 4]
    cipher.throttling_nested_splice(a, 2)
    assert a == [3, 2, 1, 4]
    cipher.throttling_nested_splice(a, 0)
    assert a == [3, 2, 1, 4]


def test_throttling_prepend():
    a = [1, 2, 3, 4]
    cipher.throttling_prepend(a, 1)
    assert a == [4, 1, 2, 3]
    a = [1, 2, 3, 4]
    cipher.throttling_prepend(a, 2)
    assert a == [3, 4, 1, 2]


def test_throttling_swap():
    a = [1, 2, 3, 4]
    cipher.throttling_swap(a, 3)
    assert a == [4, 2, 3, 1]


def test_js_splice():
    mapping = {

    }
    for args, result in mapping.items():
        a = [1, 2, 3, 4]
        assert cipher.js_splice(a, *args) == result


def test_get_throttling_function_name(base_js):
    base_js_code_fragments = [
        # Values expected as of 2022/02/04:
        {
            'raw_var' : r'var Apa=[hha]',
            'raw_code': r'a.url="";a.C&&(b=a.get("n"))&&(b=Apa[0](b),a.set("n",b),'
                        r'Apa.length||hha(""))}};',
            'nfunc_name': 'hha'
        },
        # Values expected as of 2022/04/15:
        {
            'raw_var' : r'var $x=[uq]',
            'raw_code': r'a.url="";a.D&&(b=a.get("n"))&&(b=$x[0](b),a.set("n",b),'
                        r'$x.length||uq(""))',
            'nfunc_name': 'uq'
        }
    ]
    for code_fragment, base_js_file in zip(base_js_code_fragments, base_js, strict=False):
        assert code_fragment['raw_var'] in base_js_file
        assert code_fragment['raw_code'] in base_js_file
        func_name = cipher.get_throttling_function_name(base_js_file)
        assert func_name == code_fragment['nfunc_name']


def test_get_initial_function_name_skips_uri_builtins():
    only_builtin = '1&&p.set(q[0].toString(),decodeURIComponent(r))'
    with pytest.raises(RegexMatchError):
        cipher.get_initial_function_name(only_builtin)

    with_real_fn = (
        '1&&p.set(q[0].toString(),decodeURIComponent(r));'
        'c&&a.set("sig",encodeURIComponent(realSig(r)))'
    )
    assert cipher.get_initial_function_name(with_real_fn) == 'realSig'


def test_get_transform_plan_matches_transform_calls():
    js = (
        'ab=function(a){a=a.split("");foo=bar;return a.join("")};'
        'ab=function(a){a=a.split("");$x.yZ(a,2);$x["w"](a,3);return a.join("")}'
    )
    assert cipher.get_transform_plan(js) == ['$x.yZ(a,2)', '$x["w"](a,3)']


def test_cipher_handles_dollar_var_and_method_names():
    js = (
        'var $x={'
        'a$b:function(a){a.reverse()}, '
        'c$d:function(a,b){a.splice(0,b)}};'
        'ab=function(a){a=a.split("");$x.a$b(a,0);$x.c$d(a,1);return a.join("")};'
        'a.C&&(b=a.get("n"))&&(b=nh(b),a.set("n",b))}};'
        'nh=function(a){var b=a.split(""),c=[null,function(d){d.reverse()}];'
        'try{c[1](c[0])}catch(d){return"err_"+a}return b.join("")}'
    )
    c = cipher.Cipher(js)
    assert c.get_signature('abcd') == 'cba'
    assert c.parse_function('$x.a$b(a,15)') == ('a$b', 15)


@pytest.mark.parametrize(
    ('js', 'expected'),
    [
        (
            'a.C&&(b=a.get("n"))&&(b=kha(b),a.set("n",b))}};',
            'kha',
        ),
        (
            'a.C&&(b=a.get("n"))&&(b=Bpa[0](b),a.set("n",b),Bpa.length||iha(""));',
            'iha',
        ),
        (
            'var Bpa=[iha],other=1;'
            'if(true){(b=Bpa[0](b))}',
            'iha',
        ),
    ],
)
def test_get_throttling_function_name_variants(js, expected):
    assert cipher.get_throttling_function_name(js) == expected


def test_throttling_helpers_raise_regex_match_error_when_missing():
    js_missing_def = 'a.C&&(b=a.get("n"))&&(b=kha(b),a.set("n",b))}};'
    with pytest.raises(RegexMatchError):
        cipher.get_throttling_function_code(js_missing_def)

    js_missing_array_and_try = (
        'a.C&&(b=a.get("n"))&&(b=kha(b),a.set("n",b))}};'
        'kha=function(a){return a}'
    )
    with pytest.raises(RegexMatchError):
        cipher.get_throttling_function_array(js_missing_array_and_try)
    with pytest.raises(RegexMatchError):
        cipher.get_throttling_plan(js_missing_array_and_try)
