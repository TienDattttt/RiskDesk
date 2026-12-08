import unittest
from configure_preview_proxy import configure, UPSTREAM


class PreviewProxyTests(unittest.TestCase):
    def test_preserves_static_routes_and_disables_api_caching(self):
        original = {'version': 3, 'routes': [{'handle': 'filesystem'}]}
        result = configure(original, UPSTREAM)
        self.assertEqual(original['routes'], [{'handle': 'filesystem'}])
        self.assertEqual(result['routes'][2:], original['routes'])
        for route in result['routes'][:2]:
            self.assertTrue(route['dest'].startswith(UPSTREAM + '/'))
            self.assertEqual(route['headers']['Cache-Control'], 'private, no-store')
            self.assertEqual(route['headers']['x-vercel-enable-rewrite-caching'], '0')

    def test_rejects_production_or_arbitrary_upstreams(self):
        for target in ['https://api-52-77-1-54.sslip.io', 'https://example.com', UPSTREAM + '/path']:
            with self.assertRaises(AssertionError):
                configure({'version': 3}, target)


if __name__ == '__main__':
    unittest.main()
