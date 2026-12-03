"""Tests for fallback_resolvers routing and WeChat Channels URL validation/ID normalization."""
import json
import subprocess
import unittest
from unittest.mock import MagicMock, patch

import anonymous_sources as anonymous
import failures
import resources
import sources


SPH_URL = 'https://weixin.qq.com/sph/Example01'
PREVIEW_URL = 'https://channels.weixin.qq.com/finder-preview/pages/sph?id=Example01'


class FallbackResolverAndChannelsTests(unittest.TestCase):
    def _config(self, enabled=True):
        return {
            'anonymous_api': {'enabled': enabled, 'platforms': ['视频号', 'YouTube']},
            'fallback_resolvers': {
                'weixin.qq.com': ['resolver', '--url', '{url}'],
                'channels.weixin.qq.com': ['resolver', '--url', '{url}'],
            },
        }

    def test_channels_share_and_preview_urls_normalize_to_same_stable_id(self):
        self.assertEqual(anonymous.stable_id(SPH_URL), 'Example01')
        self.assertEqual(anonymous.stable_id(PREVIEW_URL), 'Example01')
        self.assertEqual(anonymous.stable_id(PREVIEW_URL + '&theme=dark'), 'Example01')

    @patch('sources.subprocess.run')
    @patch('anonymous_sources.api_metadata')
    def test_non_video_weixin_urls_fail_before_network_or_fallback(self, api, run):
        for bad_url in (
            'https://weixin.qq.com/',
            'https://weixin.qq.com/r/qrcode123',
            'https://channels.weixin.qq.com/platform/login',
            'https://channels.weixin.qq.com/finder-preview/pages/sph',
        ):
            with self.subTest(url=bad_url), self.assertRaises(failures.WorkflowError) as raised:
                sources.metadata(bad_url, config=self._config())
            self.assertEqual(failures.describe(raised.exception)['error_code'], 'invalid_input')
        api.assert_not_called()
        run.assert_not_called()

    @patch('sources.subprocess.run')
    @patch('anonymous_sources.api_metadata')
    def test_anonymous_success_does_not_call_fallback_resolver(self, api, run):
        api.return_value = {'id': 'Example01', 'media_url': 'https://media.example/v.mp4'}
        result = sources.metadata(SPH_URL, config=self._config())
        self.assertEqual(result['id'], 'Example01')
        api.assert_called_once()
        run.assert_not_called()

    @patch('sources.subprocess.run')
    @patch('anonymous_sources.api_metadata')
    def test_channels_anonymous_failure_or_rate_limit_uses_fallback_resolver(self, api, run):
        payload = json.dumps({
            'id': 'Example01',
            'title': 'Fallback title',
            'author': 'Author',
            'media_url': 'https://cdn.example/video.mp4',
            'duration': 42,
            'transfer': 'curl',
        })
        run.return_value = MagicMock(stdout=payload)
        for exc in (
            ValueError('匿名解析失败'),
            failures.WorkflowError('限流', {'error_code': 'rate_limited', 'retryable': True, 'recovery_hint': 'later'}),
        ):
            api.side_effect = exc
            for url in (SPH_URL, PREVIEW_URL):
                with self.subTest(exc=type(exc).__name__, url=url):
                    result = sources.metadata(url, config=self._config())
                    self.assertEqual(result['id'], 'Example01')
                    self.assertEqual(result['acquisition'], 'configured_resolver')
                    self.assertEqual(result['media_url'], 'https://cdn.example/video.mp4')
                    self.assertEqual(result['acquisition_attempts'], [
                        {'route': 'anonymous_api', 'status': 'failed'},
                        {'route': 'fallback_resolver', 'status': 'success'},
                    ])

    @patch('sources.subprocess.run')
    @patch('sources._metadata_native', side_effect=ValueError('yt-dlp unsupported'))
    def test_disabled_anonymous_api_still_uses_fallback_resolver(self, native, run):
        run.return_value = MagicMock(stdout=json.dumps({'id': 'Example01', 'title': 'T', 'media_url': 'https://cdn.example/v.mp4'}))
        result = sources.metadata(SPH_URL, config=self._config(enabled=False))
        self.assertEqual(result['acquisition'], 'configured_resolver')
        self.assertEqual(result['acquisition_attempts'][-1], {'route': 'fallback_resolver', 'status': 'success'})
        native.assert_called_once()

    @patch('sources.subprocess.run')
    @patch('anonymous_sources.api_metadata', side_effect=resources.ResourceLimit('over budget'))
    def test_resource_limit_never_triggers_fallback_resolver(self, api, run):
        with self.assertRaises(resources.ResourceLimit):
            sources.metadata(SPH_URL, config=self._config())
        run.assert_not_called()

    @patch('sources.subprocess.run')
    @patch('sources._metadata_native', side_effect=ValueError('auth failed'))
    def test_explicit_cookies_never_triggers_fallback_resolver(self, native, run):
        with self.assertRaises(ValueError):
            sources.metadata(SPH_URL, cookies='user.txt', config=self._config())
        run.assert_not_called()

    @patch('sources.subprocess.run', side_effect=subprocess.CalledProcessError(1, ['resolver'], stderr='Cookie: SECRET_VALUE'))
    @patch('anonymous_sources.api_metadata', side_effect=ValueError('api down https://host/?token=API_SECRET'))
    def test_both_routes_failing_sanitizes_secrets(self, api, run):
        with self.assertRaises(ValueError) as raised:
            sources.metadata(SPH_URL, config=self._config())
        message = str(raised.exception)
        self.assertNotIn('SECRET_VALUE', message)
        self.assertNotIn('API_SECRET', message)
        self.assertIn('兜底解析器也未成功', message)


if __name__ == '__main__':
    unittest.main()
