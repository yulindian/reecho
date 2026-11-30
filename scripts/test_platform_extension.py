"""Platform routing contracts; all identifiers and media are synthetic."""
import unittest
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import sources
import anonymous_sources as anonymous


CASES = {
    'Instagram': 'https://www.instagram.com/reel/Example_01/',
    'TikTok': 'https://www.tiktok.com/@example/video/1234567890123456789',
    '快手': 'https://www.kuaishou.com/short-video/Example01',
    'X/Twitter': 'https://x.com/example/status/123456789',
    'Facebook': 'https://www.facebook.com/watch/?v=123456789',
    'Vimeo': 'https://vimeo.com/123456789',
    'Dailymotion': 'https://www.dailymotion.com/video/xexample',
    'Reddit': 'https://www.reddit.com/r/example/comments/abc123/example/',
    'Twitch': 'https://www.twitch.tv/videos/123456789',
    'SoundCloud': 'https://soundcloud.com/example/track',
    '西瓜视频': 'https://www.ixigua.com/123456789',
    'AcFun': 'https://www.acfun.cn/v/ac123456789',
}
CFG = {'anonymous_api': {'enabled': True, 'platforms': ['Instagram', 'TikTok', '快手']}}


class PlatformExtensionTests(unittest.TestCase):
    def test_platform_names_and_host_boundaries(self):
        for name, url in CASES.items():
            with self.subTest(name=name):
                self.assertEqual(sources.platform(url), name)
        for host, name in [('vm.tiktok.com','TikTok'), ('vt.tiktok.com','TikTok'),
                           ('v.kuaishou.com','快手'), ('m.gifshow.com','快手'),
                           ('twitter.com','X/Twitter'), ('fb.watch','Facebook'),
                           ('dai.ly','Dailymotion'), ('v.redd.it','Reddit')]:
            self.assertEqual(sources.platform('https://'+host+'/example'), name)
            self.assertEqual(sources.platform('https://'+host+'.evil.example/example'), '其他平台')

    @patch('sources._metadata_native')
    @patch('anonymous_sources.api_metadata')
    def test_kuaishou_uses_enabled_parser_for_both_media_modes(self, api, native):
        api.return_value = {'id':'Example01','media_url':'https://media.example/video.mp4'}
        for video in (False, True):
            self.assertEqual(sources.metadata(CASES['快手'],config=CFG,video=video)['id'],'Example01')
        self.assertEqual(api.call_count,2); native.assert_not_called()

    @patch('sources._metadata_native', side_effect=ValueError('blocked'))
    @patch('anonymous_sources.api_metadata')
    def test_credentials_and_disabled_parser_never_use_anonymous_service(self, api, native):
        for name in ('Instagram','TikTok','快手'):
            for cfg,cookies in [(CFG,'private.txt'), ({},None)]:
                with self.assertRaises(ValueError):sources.metadata(CASES[name],cookies=cookies,config=cfg)
        api.assert_not_called()

    @patch('sources._metadata_native', side_effect=ValueError('blocked'))
    @patch('anonymous_sources.api_metadata')
    def test_ins_tiktok_native_failure_can_use_configured_fallback(self, api, native):
        api.return_value={'id':'fixture','media_url':'https://media.example/video.mp4'}
        for name in ('Instagram','TikTok'):
            self.assertEqual(sources.metadata(CASES[name],config=CFG)['id'],'fixture')
        self.assertEqual(api.call_count,2)

    @patch('anonymous_sources.public_get')
    def test_new_platform_parser_accepts_single_video_and_rejects_image(self, get):
        for name in ('Instagram','TikTok','快手'):
            for kind in ('video','image'):
                response=Mock();response.json.return_value={'code':200,'data':{
                    'type':kind,'title':'Synthetic','url':'https://media.example/video.mp4'}}
                get.return_value=response
                if kind=='video':
                    self.assertEqual(anonymous.api_metadata(CASES[name],name,CFG)['platform'],name)
                else:
                    with self.assertRaises(ValueError):anonymous.api_metadata(CASES[name],name,CFG)

    @patch('sources._metadata_native')
    @patch('anonymous_sources.api_metadata')
    def test_profiles_photos_live_and_collections_fail_before_network(self, api, native):
        for url in ('https://www.instagram.com/example/', 'https://www.instagram.com/stories/example/123/',
                    'https://www.tiktok.com/@example', 'https://www.tiktok.com/@example/photo/123',
                    'https://www.kuaishou.com/profile/example', 'https://live.kuaishou.com/u/example'):
            with self.subTest(url=url),self.assertRaises(ValueError):sources.metadata(url,config=CFG)
        native.assert_not_called();api.assert_not_called()

    @patch('sources.check_public_url')
    @patch('yt_dlp.YoutubeDL')
    def test_native_routes_preserve_queries_and_support_audio_video(self, factory, check):
        downloader=factory.return_value.__enter__.return_value
        downloader.extract_info.return_value={'id':'fixture','title':'Synthetic','url':'https://media.example/v.mp4'}
        for name,url in CASES.items():
            if name=='快手':continue
            for video in (False,True):
                source=url+('&' if '?' in url else '?')+'sig=a%2Bb&x=1&x=2'
                result=sources.metadata(source,config={},video=video)
                self.assertEqual(result['platform'],name)
                downloader.extract_info.assert_called_with(source,download=False)
                self.assertEqual(factory.call_args.args[0]['format'],sources._VIDEO_FORMAT if video else 'bestaudio/best')

    @patch('sources.check_public_url')
    @patch('yt_dlp.YoutubeDL')
    def test_ongoing_livestreams_are_not_finite_transcriptions(self, factory, check):
        downloader=factory.return_value.__enter__.return_value
        for status in ('is_live','is_upcoming','post_live'):
            downloader.extract_info.return_value={'id':'fixture','title':'Synthetic','url':'https://media.example/v.mp4','live_status':status}
            with self.assertRaises(ValueError):sources.metadata(CASES['Twitch'],config={})

    @patch('sources.check_public_url')
    @patch('yt_dlp.YoutubeDL')
    @patch('anonymous_sources.api_metadata')
    def test_native_album_rejection_does_not_fall_back_to_first_item(self, api, factory, check):
        factory.return_value.__enter__.return_value.extract_info.return_value={
            '_type':'playlist','entries':[{'id':'first','url':'https://media.example/first.mp4'}]}
        with self.assertRaises(ValueError):sources.metadata(CASES['Instagram'],config=CFG)
        api.assert_not_called()

    @patch('anonymous_sources.public_get')
    def test_parser_rejects_foreign_hosts_and_credentials(self, get):
        for name,url in CASES.items():
            if name not in CFG['anonymous_api']['platforms']:continue
            for bad in (url.replace('https://','https://private:secret@'),
                        'https://www.instagram.com.evil.example/reel/Example01/'):
                with self.assertRaises(ValueError):anonymous.api_metadata(bad,name,CFG)
        get.assert_not_called()

    def test_named_native_platforms_have_installed_extractors(self):
        from yt_dlp.extractor import gen_extractor_classes
        extractors=[cls for cls in gen_extractor_classes() if cls.IE_NAME!='generic']
        for name,url in CASES.items():
            if name=='快手':continue
            with self.subTest(name=name):self.assertTrue(any(cls.suitable(url) for cls in extractors))

    @patch('sources._metadata_native')
    def test_instagram_username_and_embed_links_are_supported(self,native):
        native.return_value={'id':'fixture'}
        for url in ('https://www.instagram.com/example/reel/Example01/',
                    'https://www.instagram.com/p/Example01/embed/'):
            self.assertEqual(sources.metadata(url,config={})['id'],'fixture')

    def test_three_platforms_reach_real_video_validation_and_audio_preparation(self):
        import transcribe as cli
        import video_download
        import documents
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);fixture=root/'fixture.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=64x64:r=10',
                            '-f','lavfi','-i','sine=frequency=440:sample_rate=16000','-t','1',
                            '-c:v','mpeg4','-c:a','aac',str(fixture)],check=True,capture_output=True)
            def acquire(info,job,*args,**kwargs):
                dest=Path(job)/'source.mp4';shutil.copyfile(fixture,dest);return dest
            cfg={**CFG,'runtime':str(root/'runtime'),'output':str(root/'out'),'asr_language':'auto'}
            for name in ('Instagram','TikTok','快手'):
                url=CASES[name]
                info={'id':'fixture','title':'Synthetic','platform':name,'source_url':url,
                      'resolved_url':url,'acquisition':'yt-dlp','duration':1,
                      'media_url':'https://media.example/fixture.mp4'}
                with patch('sources._metadata_native',return_value=info), \
                     patch('anonymous_sources.api_metadata',return_value=info), \
                     patch('sources.acquire',side_effect=acquire),patch('engine.asr') as asr:
                    result=video_download.download(url,None,cfg,cfg['output'],cli.job_lock)
                    self.assertEqual(result['status'],'video_ready')
                    self.assertTrue(Path(result['video_path']).is_file())
                    args=argparse.Namespace(input=url,job=None,limit_seconds=None,output=None,cookies=None,
                                            source_url=None,title=None,speakers='auto',speaker_evidence='',prepare_only=True)
                    prepared=cli.run(args,cfg)
                    self.assertEqual(prepared['status'],'audio_ready')
                    receipt=documents.read_json(Path(prepared['job'])/'audio-receipt.json')
                    self.assertEqual(receipt['platform'],name)
                    self.assertEqual(receipt['sample_rate'],16000)
                    asr.assert_not_called()


if __name__ == '__main__':unittest.main()
