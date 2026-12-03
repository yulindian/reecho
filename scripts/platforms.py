"""Named media sources; unknown public URLs retain yt-dlp generic support."""
import re
from urllib.parse import parse_qs, urlsplit

import failures


PLATFORM_HOSTS = {
    '小红书': ('xiaohongshu.com', 'xhslink.cn', 'xhslink.com'),
    '小宇宙': ('xiaoyuzhoufm.com',),
    '抖音': ('douyin.com', 'iesdouyin.com', 'amemv.com'),
    '视频号': ('weixin.qq.com', 'channels.weixin.qq.com'),
    'B站': ('bilibili.com', 'b23.tv'),
    'YouTube': ('youtube.com', 'youtu.be'),
    'Instagram': ('instagram.com',),
    'TikTok': ('tiktok.com',),
    '快手': ('kuaishou.com', 'gifshow.com'),
    'X/Twitter': ('twitter.com', 'x.com'),
    'Facebook': ('facebook.com', 'fb.watch'),
    'Vimeo': ('vimeo.com',),
    'Dailymotion': ('dailymotion.com', 'dai.ly'),
    'Reddit': ('reddit.com', 'redd.it'),
    'Twitch': ('twitch.tv',),
    'SoundCloud': ('soundcloud.com',),
    '西瓜视频': ('ixigua.com',),
    'AcFun': ('acfun.cn',),
}


def platform(url):
    host = (urlsplit(url).hostname or '').lower()
    for name, hosts in PLATFORM_HOSTS.items():
        if any(host == item or host.endswith('.' + item) for item in hosts):
            return name
    return '其他平台'


def invalid_media(message):
    return failures.WorkflowError(message, {
        'error_code': 'invalid_input', 'retryable': False,
        'recovery_hint': '提供单条已发布音视频链接；主页、图集、合集和进行中的直播不作为单条转录。',
    })


def validate_single_url(url, provider):
    """Reject known non-video inputs before contacting an external parser.

    Short links keep their original bytes. Their resolved content is checked by
    the downloader/parser and ffprobe; a hostname alone never enables a service.
    """
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    path = parsed.path.rstrip('/')
    valid = True
    if provider == 'Instagram':
        valid = bool(re.fullmatch(r'/(?:[\w.]+/)?(?:p|reel|reels|tv)/[\w-]+(?:/embed)?', path)
                     or re.fullmatch(r'/share/(?:reel|p)/[\w-]+', path))
    elif provider == 'TikTok':
        valid = bool(re.fullmatch(r'/@[^/]+/video/\d+', path)
                     or re.fullmatch(r'/(?:t|embed/v2)/[\w-]+', path)
                     or (host in ('vm.tiktok.com', 'vt.tiktok.com')
                         and re.fullmatch(r'/[\w-]+', path)))
    elif provider == '快手':
        valid = not host.startswith('live.') and bool(
            re.fullmatch(r'/(?:short-video|f|fw/photo)/[\w-]+', path)
            or (host == 'v.kuaishou.com' and re.fullmatch(r'/[\w-]+', path)))
    elif provider == '视频号':
        ids = parse_qs(parsed.query).get('id', [])
        valid = bool(
            re.fullmatch(r'/sph/[A-Za-z0-9_-]+', path)
            or (host == 'channels.weixin.qq.com'
                and path == '/finder-preview/pages/sph'
                and len(ids) == 1
                and re.fullmatch(r'[A-Za-z0-9_-]+', ids[0])))
    if not valid:
        raise invalid_media(f'{provider}需要单条已发布视频链接，不能使用主页、图集、故事或直播入口')
