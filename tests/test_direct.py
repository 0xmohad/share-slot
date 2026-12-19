import json
import pytest

CONTRACT = 'contracts/share_slot.py'
SDK = 'v0.2.16'
ITEM = 'Ten foldable chairs for indoor events.'
TERMS = 'Chairs may only be used indoors and must be returned clean.'
NEED = 'Four foldable chairs for an indoor workshop.'
PROMPT = r'.*Compare a shared item.*'


def load(text):
    return json.loads(text)


def answer(item_fit='MATCH', terms_fit='MATCH'):
    return {'item_fit': item_fit, 'terms_fit': terms_fit,
            'item_quote': 'foldable chairs', 'terms_quote': 'only be used indoors',
            'need_quote': 'for an indoor workshop'}


def mock(vm, result):
    vm.clear_mocks()
    vm.mock_llm(PROMPT, json.dumps(result))


def setup(direct_deploy):
    c = direct_deploy(CONTRACT, sdk_version=SDK)
    from genlayer import Address
    return c, Address('0x' + 'b' * 40), Address('0x' + 'c' * 40)


def offer(c, quantity=10):
    return c.create_offer(ITEM, TERMS, quantity)


def request(c, vm, who, quantity=4, offer_id='0'):
    with vm.prank(who):
        return c.request_loan(offer_id, NEED, quantity)


def assert_stock(c, available, reserved, out, offer_id='0'):
    row = load(c.get_offer(offer_id))
    assert (row['available'], row['reserved'], row['out']) == (available, reserved, out)
    assert row['total'] == available + reserved + out


def test_full_lifecycle_and_replays(direct_vm, direct_deploy):
    c, borrower, _ = setup(direct_deploy)
    assert load(c.get_counts()) == {'offers': 0, 'requests': 0}
    assert offer(c) == '0'
    assert request(c, direct_vm, borrower) == '0'
    assert load(c.get_counts()) == {'offers': 1, 'requests': 1}
    mock(direct_vm, answer())
    with direct_vm.prank(borrower):
        assert c.assess('0') == 'MATCH'
    assert direct_vm.run_validator() is True
    assert c.reserve('0') == 'RESERVED'
    assert_stock(c, 6, 4, 0)
    with direct_vm.expect_revert('not a match'):
        c.reserve('0')
    assert c.mark_handed('0') == 'HANDED'
    assert_stock(c, 6, 0, 4)
    with direct_vm.expect_revert('cannot be cancelled'):
        c.cancel('0')
    with direct_vm.prank(borrower):
        assert c.confirm_received('0') == 'IN_USE'
        assert c.report_return('0') == 'RETURN_REPORTED'
    assert_stock(c, 6, 0, 4)
    assert c.confirm_return('0') == 'RETURNED'
    assert_stock(c, 10, 0, 0)
    with direct_vm.expect_revert('Return has not been reported'):
        c.confirm_return('0')
    assert load(c.get_request('0'))['status'] == 'RETURNED'


def test_competing_reservations_and_cancel(direct_vm, direct_deploy):
    c, b, other = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b, 6)
    request(c, direct_vm, other, 5)
    mock(direct_vm, answer())
    assert c.assess('0') == 'MATCH'
    assert c.assess('1') == 'MATCH'
    c.reserve('0')
    assert_stock(c, 4, 6, 0)
    with direct_vm.expect_revert('Insufficient available quantity'):
        c.reserve('1')
    assert load(c.get_request('1'))['status'] == 'MATCH'
    with direct_vm.prank(b):
        assert c.cancel('0') == 'CANCELLED'
    assert_stock(c, 10, 0, 0)
    c.reserve('1')
    assert_stock(c, 5, 5, 0)
    with direct_vm.expect_revert('cannot be cancelled'):
        c.cancel('0')
    assert_stock(c, 5, 5, 0)


def test_closed_offer_preserves_existing_loan(direct_vm, direct_deploy):
    c, b, other = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    request(c, direct_vm, other)
    mock(direct_vm, answer())
    c.assess('0')
    c.reserve('0')
    assert c.close_offer('0') == 'CLOSED'
    with direct_vm.expect_revert('already closed'):
        c.close_offer('0')
    with direct_vm.expect_revert('Offer is closed'):
        c.assess('1')
    with direct_vm.prank(other):
        with direct_vm.expect_revert('Offer is closed'):
            c.request_loan('0', NEED, 1)
        assert c.cancel('1') == 'CANCELLED'
    c.mark_handed('0')
    with direct_vm.prank(b):
        c.confirm_received('0')
        c.report_return('0')
    c.confirm_return('0')
    assert_stock(c, 10, 0, 0)
    assert load(c.get_offer('0'))['active'] is False


def test_unauthorized_and_invalid_order(direct_vm, direct_deploy):
    c, b, stranger = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    with direct_vm.prank(stranger):
        for fn in [c.assess, c.reserve, c.cancel, c.mark_handed, c.confirm_received, c.report_return, c.confirm_return]:
            with direct_vm.expect_revert():
                fn('0')
        with direct_vm.expect_revert('Only the owner'):
            c.close_offer('0')
    with direct_vm.expect_revert('not a match'):
        c.reserve('0')
    with direct_vm.prank(b):
        for fn in [c.confirm_received, c.report_return]:
            with direct_vm.expect_revert():
                fn('0')
    with direct_vm.expect_revert():
        c.confirm_return('0')
    assert_stock(c, 10, 0, 0)
    assert load(c.get_request('0'))['status'] == 'PENDING'


@pytest.mark.parametrize(('item_fit','terms_fit','expected'), [
    ('MATCH','MATCH','MATCH'), ('NO_MATCH','MATCH','NO_MATCH'),
    ('MATCH','NO_MATCH','NO_MATCH'), ('UNCLEAR','NO_MATCH','NO_MATCH'),
    ('NO_MATCH','UNCLEAR','NO_MATCH'), ('UNCLEAR','MATCH','REVIEW'),
    ('MATCH','UNCLEAR','REVIEW'), ('UNCLEAR','UNCLEAR','REVIEW'),
])
def test_assessment_rules(direct_vm, direct_deploy, item_fit, terms_fit, expected):
    c, b, _ = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    mock(direct_vm, answer(item_fit, terms_fit))
    assert c.assess('0') == expected
    with direct_vm.expect_revert('not pending'):
        c.assess('0')
    if expected != 'MATCH':
        with direct_vm.expect_revert('not a match'):
            c.reserve('0')
    assert_stock(c, 10, 0, 0)


@pytest.mark.parametrize('mutation', ['not_object', 'missing', 'extra', 'bad_fit', 'bad_terms', 'fake_item', 'fake_terms', 'fake_need', 'short_quote', 'wrong_type'])
def test_bad_output_rolls_back(direct_vm, direct_deploy, mutation):
    c, b, _ = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    v = answer()
    if mutation == 'not_object': v = []
    if mutation == 'missing': del v['item_fit']
    if mutation == 'extra': v['extra'] = 'x'
    if mutation == 'bad_fit': v['item_fit'] = 'OK'
    if mutation == 'bad_terms': v['terms_fit'] = 'OK'
    if mutation == 'fake_item': v['item_quote'] = 'invented source'
    if mutation == 'fake_terms': v['terms_quote'] = 'invented source'
    if mutation == 'fake_need': v['need_quote'] = 'invented source'
    if mutation == 'short_quote': v['need_quote'] = 'indoor'
    if mutation == 'wrong_type': v['need_quote'] = None
    mock(direct_vm, v)
    with direct_vm.expect_revert('Invalid or ungrounded'):
        c.assess('0')
    assert load(c.get_request('0'))['status'] == 'PENDING'
    assert_stock(c, 10, 0, 0)


def test_validator_comparison(direct_vm, direct_deploy):
    c, b, _ = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    lead = answer()
    mock(direct_vm, lead)
    c.assess('0')
    assert direct_vm.run_validator() is True
    alt_quote = dict(lead, item_quote='chairs for indoor events')
    mock(direct_vm, alt_quote)
    assert direct_vm.run_validator() is True
    mock(direct_vm, answer('UNCLEAR', 'MATCH'))
    assert direct_vm.run_validator() is False
    mock(direct_vm, answer('MATCH', 'NO_MATCH'))
    assert direct_vm.run_validator() is False
    mock(direct_vm, lead)
    assert direct_vm.run_validator(leader_result=json.dumps(dict(lead, item_quote='invented source'))) is False
    assert direct_vm.run_validator(leader_result='not json') is False
    assert direct_vm.run_validator(leader_error=Exception('failed')) is False


@pytest.mark.parametrize('value', [0, -1, 1001])
def test_invalid_offer_quantities(direct_vm, direct_deploy, value):
    c, _, _ = setup(direct_deploy)
    with direct_vm.expect_revert('Quantity must be'):
        c.create_offer(ITEM, TERMS, value)
    assert load(c.get_counts())['offers'] == 0


@pytest.mark.parametrize('bad', ['', 'too short', 'a' * 1201])
def test_invalid_text(direct_vm, direct_deploy, bad):
    c, b, _ = setup(direct_deploy)
    with direct_vm.expect_revert('Text must contain'):
        c.create_offer(bad, TERMS, 1)
    with direct_vm.expect_revert('Text must contain'):
        c.create_offer(ITEM, bad, 1)
    offer(c)
    with direct_vm.prank(b):
        with direct_vm.expect_revert('Text must contain'):
            c.request_loan('0', bad, 1)


def test_quantity_owner_and_unknown(direct_vm, direct_deploy):
    c, b, _ = setup(direct_deploy)
    with direct_vm.expect_revert('Unknown offer'):
        c.get_offer('404')
    with direct_vm.expect_revert('Unknown request'):
        c.get_request('404')
    with direct_vm.expect_revert('Unknown offer'):
        c.request_loan('404', NEED, 1)
    with direct_vm.expect_revert('Unknown request'):
        c.assess('404')
    offer(c)
    with direct_vm.prank(b):
        for q in (0, -1, 11):
            with direct_vm.expect_revert('Invalid requested quantity'):
                c.request_loan('0', NEED, q)
    assert load(c.get_counts()) == {'offers': 1, 'requests': 0}


def test_multi_offers_do_not_mix(direct_vm, direct_deploy):
    c, b, _ = setup(direct_deploy)
    assert offer(c, 10) == '0'
    assert offer(c, 3) == '1'
    assert request(c, direct_vm, b, 2, '1') == '0'
    mock(direct_vm, answer())
    c.assess('0')
    c.reserve('0')
    assert_stock(c, 10, 0, 0, '0')
    assert_stock(c, 1, 2, 0, '1')


def test_closed_prevents_further_reservations_but_can_cancel(direct_vm, direct_deploy):
    c, b, other = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b, 4)
    request(c, direct_vm, other, 3)
    mock(direct_vm, answer())
    c.assess('0')
    c.assess('1')
    c.reserve('0')
    c.close_offer('0')
    with direct_vm.expect_revert('Offer is closed'):
        c.reserve('1')
    with direct_vm.prank(b):
        c.cancel('0')
    assert_stock(c, 10, 0, 0)
    assert load(c.get_request('1'))['status'] == 'MATCH'


def test_multiple_independent_outstanding_loans(direct_vm, direct_deploy):
    c, b, other = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b, 4)
    request(c, direct_vm, other, 6)
    mock(direct_vm, answer())
    c.assess('0')
    c.assess('1')
    c.reserve('0')
    c.reserve('1')
    assert_stock(c, 0, 10, 0)
    c.mark_handed('0')
    assert_stock(c, 0, 6, 4)
    c.mark_handed('1')
    assert_stock(c, 0, 0, 10)
    with direct_vm.prank(other):
        c.confirm_received('1')
        c.report_return('1')
    c.confirm_return('1')
    assert_stock(c, 6, 0, 4)
    with direct_vm.prank(b):
        c.confirm_received('0')
        c.report_return('0')
    c.confirm_return('0')
    assert_stock(c, 10, 0, 0)


@pytest.mark.parametrize('state', ['PENDING', 'MATCH', 'NO_MATCH', 'REVIEW'])
def test_cancel_without_reservation(direct_vm, direct_deploy, state):
    c, b, _ = setup(direct_deploy)
    offer(c)
    request(c, direct_vm, b)
    if state != 'PENDING':
        labels = {'MATCH': ('MATCH','MATCH'), 'NO_MATCH': ('NO_MATCH','MATCH'), 'REVIEW': ('UNCLEAR','MATCH')}
        mock(direct_vm, answer(*labels[state]))
        assert c.assess('0') == state
    with direct_vm.prank(b):
        assert c.cancel('0') == 'CANCELLED'
    assert_stock(c, 10, 0, 0)
    with direct_vm.expect_revert('not pending'):
        c.assess('0')


def test_quantity_boundaries(direct_vm, direct_deploy):
    c, b, _ = setup(direct_deploy)
    assert offer(c, 1) == '0'
    assert offer(c, 1000) == '1'
    assert request(c, direct_vm, b, 1, '0') == '0'
    assert request(c, direct_vm, b, 1000, '1') == '1'
    assert_stock(c, 1, 0, 0, '0')
    assert_stock(c, 1000, 0, 0, '1')


def test_one_account_full_lifecycle(direct_vm, direct_deploy):
    c, _, stranger = setup(direct_deploy)
    offer(c, 10)
    assert c.request_loan('0', NEED, 4) == '0'
    assert load(c.get_offer('0'))['owner'] == load(c.get_request('0'))['requester']
    assert_stock(c, 10, 0, 0)
    mock(direct_vm, answer())
    assert c.assess('0') == 'MATCH'
    assert direct_vm.run_validator() is True
    assert c.reserve('0') == 'RESERVED'
    assert_stock(c, 6, 4, 0)
    with direct_vm.prank(stranger):
        with direct_vm.expect_revert('Only the owner'):
            c.mark_handed('0')
    assert c.mark_handed('0') == 'HANDED'
    assert_stock(c, 6, 0, 4)
    assert c.confirm_received('0') == 'IN_USE'
    assert c.report_return('0') == 'RETURN_REPORTED'
    assert c.confirm_return('0') == 'RETURNED'
    assert_stock(c, 10, 0, 0)
    assert load(c.get_request('0'))['status'] == 'RETURNED'


def test_one_account_competition_cancel_and_excess(direct_vm, direct_deploy):
    c, _, _ = setup(direct_deploy)
    offer(c, 10)
    assert c.request_loan('0', NEED, 7) == '0'
    assert c.request_loan('0', NEED, 4) == '1'
    mock(direct_vm, answer())
    assert c.assess('0') == 'MATCH'
    assert c.assess('1') == 'MATCH'
    c.reserve('0')
    assert_stock(c, 3, 7, 0)
    with direct_vm.expect_revert('Insufficient available quantity'):
        c.reserve('1')
    assert load(c.get_request('1'))['status'] == 'MATCH'
    assert c.cancel('0') == 'CANCELLED'
    assert_stock(c, 10, 0, 0)
    c.reserve('1')
    assert_stock(c, 6, 4, 0)


def test_one_account_rejects_disagreement_and_malformed(direct_vm, direct_deploy):
    c, _, _ = setup(direct_deploy)
    offer(c)
    c.request_loan('0', NEED, 4)
    mock(direct_vm, dict(answer(), terms_quote='invented quotation'))
    with direct_vm.expect_revert('Invalid or ungrounded'):
        c.assess('0')
    assert load(c.get_request('0'))['status'] == 'PENDING'
    assert_stock(c, 10, 0, 0)
    mock(direct_vm, answer())
    c.assess('0')
    mock(direct_vm, answer('NO_MATCH', 'MATCH'))
    assert direct_vm.run_validator() is False
