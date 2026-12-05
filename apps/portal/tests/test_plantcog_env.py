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


if __name__ == '__main__':
    unittest.main()
