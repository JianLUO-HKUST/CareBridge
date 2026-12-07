"""PlantCog vision credentials must survive the mock launch environment."""
import unittest

from launch import apply_plantcog_vision_env


class PlantCogVisionEnvTests(unittest.TestCase):
    def test_missing_credentials_stay_on_mock(self):
        child = {'AI_PROVIDER': 'mock'}
        apply_plantcog_vision_env(child, {'AI_PROVIDER': 'openai_compatible', 'AI_API_KEY': ''})
        self.assertEqual(child['AI_PROVIDER'], 'mock')
        self.assertNotIn('AI_API_KEY', child)

    def test_configured_credentials_replace_mock(self):
        child = {'AI_PROVIDER': 'mock', 'PORT': '8762'}
        apply_plantcog_vision_env(child, {
            'AI_API_KEY': 'secret',
            'AI_API_BASE_URL': 'https://api.example.test/v1',
            'AI_MODEL': 'gpt-6.2-sol',
            'AI_VISION_MODEL': 'gpt-6.2-sol',
        })
        self.assertEqual(child['AI_PROVIDER'], 'openai_compatible')
        self.assertEqual(child['AI_MODEL'], 'gpt-6.2-sol')
        self.assertEqual(child['AI_VISION_MODEL'], 'gpt-6.2-sol')
        self.assertEqual(child['AI_API_KEY'], 'secret')
        self.assertEqual(child['PORT'], '8762')

    def test_garden_aliases_are_accepted(self):
        child = {'AI_PROVIDER': 'mock'}
        apply_plantcog_vision_env(child, {
            'GARDEN_AI_API_KEY': 'secret',
            'GARDEN_AI_API_BASE_URL': 'https://api.example.test/v1',
            'GARDEN_AI_MODEL': 'gpt-6.2-sol',
        })
        self.assertEqual(child['AI_PROVIDER'], 'openai_compatible')
        self.assertEqual(child['AI_VISION_MODEL'], 'gpt-6.2-sol')

    def test_xunfei_requires_all_three_values(self):
        child = {'AI_PROVIDER': 'mock'}
        apply_plantcog_vision_env(child, {
            'XFYUN_APP_ID': 'app',
            'XFYUN_API_KEY': 'key',
        })
        self.assertNotIn('XFYUN_APP_ID', child)

    def test_xunfei_is_passed_without_changing_vision_mode(self):
        child = {'AI_PROVIDER': 'mock'}
        apply_plantcog_vision_env(child, {
            'XFYUN_APP_ID': 'app',
            'XFYUN_API_KEY': 'key',
            'XFYUN_API_SECRET': 'secret',
        })
        self.assertEqual(child['AI_PROVIDER'], 'mock')
        self.assertEqual(child['XFYUN_APP_ID'], 'app')
        self.assertEqual(child['XFYUN_API_KEY'], 'key')
        self.assertEqual(child['XFYUN_API_SECRET'], 'secret')

    def test_supabase_requires_both_values(self):
        child = {'SUPABASE_URL': '', 'SUPABASE_SERVICE_ROLE_KEY': ''}
        apply_plantcog_vision_env(child, {'SUPABASE_URL': 'https://example.supabase.co'})
        self.assertEqual(child['SUPABASE_URL'], '')
        self.assertEqual(child['SUPABASE_SERVICE_ROLE_KEY'], '')

    def test_supabase_is_passed_when_both_values_exist(self):
        child = {'SUPABASE_URL': '', 'SUPABASE_SERVICE_ROLE_KEY': '', 'AI_PROVIDER': 'mock'}
        apply_plantcog_vision_env(child, {
            'SUPABASE_URL': 'https://example.supabase.co',
            'SUPABASE_SERVICE_ROLE_KEY': 'service-role',
        })
        self.assertEqual(child['SUPABASE_URL'], 'https://example.supabase.co')
        self.assertEqual(child['SUPABASE_SERVICE_ROLE_KEY'], 'service-role')
        self.assertEqual(child['AI_PROVIDER'], 'mock')


if __name__ == '__main__':
    unittest.main()
