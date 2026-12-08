from django.test import TestCase
from netaddr import IPNetwork

from ipam.models import IPAddress, IPRange, Prefix
from ipam.utils import get_prefix_address_pool


class AddressPoolTestCase(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.prefix = Prefix.objects.create(prefix='10.0.0.0/24')

    def test_full_page_layout(self):
        pool = get_prefix_address_pool(self.prefix)
        self.assertEqual((pool['page'], pool['total_pages']), (1, 1))
        self.assertEqual(len(pool['blocks']), 256)
        self.assertEqual(pool['blocks'][0]['label'], '0')
        self.assertEqual(pool['blocks'][-1]['label'], '255')
        self.assertEqual(pool['blocks'][0]['state'], 'unavailable')
        self.assertEqual(str(pool['blocks'][0]['reason']), 'Network address')
        self.assertEqual(pool['blocks'][-1]['state'], 'unavailable')
        self.assertEqual(str(pool['blocks'][-1]['reason']), 'Broadcast address')
        self.assertEqual(pool['blocks'][1]['state'], 'available')

    def test_used_and_populated(self):
        ip = IPAddress.objects.create(address='10.0.0.5/24')
        IPRange.objects.create(
            start_address=IPNetwork('10.0.0.10/24'), end_address=IPNetwork('10.0.0.12/24'), mark_populated=True)
        blocks = {b['label']: b for b in get_prefix_address_pool(self.prefix)['blocks']}
        self.assertEqual(blocks['5']['state'], 'used')
        self.assertEqual(blocks['5']['ip_id'], ip.pk)
        for label in ('10', '11', '12'):
            self.assertEqual(blocks[label]['state'], 'unavailable')
            self.assertEqual(str(blocks[label]['reason']), 'Marked populated')
        self.assertEqual(blocks['13']['state'], 'available')

    def test_duplicate_ip_uses_lowest_pk(self):
        first = IPAddress.objects.create(address='10.0.0.7/24')
        IPAddress.objects.create(address='10.0.0.7/24')
        block = get_prefix_address_pool(self.prefix)['blocks'][7]
        self.assertEqual(block['state'], 'used')
        self.assertEqual(block['ip_id'], first.pk)

    def test_pool_prefix_network_and_broadcast_available(self):
        pool_prefix = Prefix.objects.create(prefix='10.9.0.0/24', is_pool=True)
        blocks = get_prefix_address_pool(pool_prefix)['blocks']
        self.assertEqual(blocks[0]['state'], 'available')
        self.assertEqual(blocks[-1]['state'], 'available')

    def test_pagination_and_clamping(self):
        prefix = Prefix.objects.create(prefix='10.1.0.0/19')
        first = get_prefix_address_pool(prefix)
        self.assertEqual((first['total_pages'], len(first['blocks'])), (8, 1024))
        self.assertEqual(first['blocks'][0]['label'], '0.0')
        self.assertEqual(first['blocks'][-1]['label'], '3.255')
        last = get_prefix_address_pool(prefix, page=8)
        self.assertEqual((last['blocks'][0]['label'], last['blocks'][-1]['label']), ('28.0', '31.255'))
        self.assertEqual(last['blocks'][-1]['state'], 'unavailable')  # broadcast
        self.assertEqual(get_prefix_address_pool(prefix, page=0)['page'], 1)
        self.assertEqual(get_prefix_address_pool(prefix, page=999)['page'], 8)
        self.assertEqual(get_prefix_address_pool(prefix, page='abc')['page'], 1)

    def test_populated_range_across_page_boundary(self):
        prefix = Prefix.objects.create(prefix='10.2.0.0/19')
        # Page 1 ends at 10.2.3.255, page 2 starts at 10.2.4.0
        IPRange.objects.create(
            start_address=IPNetwork('10.2.3.250/19'), end_address=IPNetwork('10.2.4.5/19'), mark_populated=True)
        page1 = get_prefix_address_pool(prefix, page=1)['blocks']
        page2 = get_prefix_address_pool(prefix, page=2)['blocks']
        self.assertEqual([b['state'] for b in page1[-6:]], ['unavailable'] * 6)
        self.assertEqual([b['state'] for b in page2[:6]], ['unavailable'] * 6)
        self.assertEqual(page2[6]['state'], 'available')

    def test_ipv6_rejected(self):
        prefix6 = Prefix.objects.create(prefix='2001:db8::/64')
        with self.assertRaises(ValueError):
            get_prefix_address_pool(prefix6)
