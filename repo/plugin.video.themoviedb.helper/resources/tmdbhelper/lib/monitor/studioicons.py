import time

PACK = 'resource://resource.images.studios.coloured/'
CANVAS = (161, 109)  # size of every icon in the coloured studio pack
LOGO_BOX = (153, 88)  # the logo inside it: about the pack's usual margins
FOLDER = 'studios_v1'  # change the number when make_tile changes, so old icons are not reused
SOURCE_PATH = 'https://image.tmdb.org/t/p/w500/'
RETRY_SECONDS = 600
BASENAMES = {'tv': 'network', 'movie': 'studio'}


def _lum(p):
    return (299 * p[0] + 587 * p[1] + 114 * p[2]) / 1000


def _chroma(p):
    return max(p[:3]) - min(p[:3])


def make_tile(img):
    """ TMDb logo (PIL image) as an icon in the style of the coloured studio pack: centred on a 161x109 transparent canvas,
    colours kept, black / dark grey parts white unless the logo has light parts of its own. Returns None for an empty logo """
    from PIL import Image
    img = img.convert('RGBA')
    bbox = img.getchannel('A').point(lambda a: 255 if a > 16 else 0).getbbox()
    if not bbox:
        return
    img = img.crop(bbox)
    scale = min(LOGO_BOX[0] / img.width, LOGO_BOX[1] / img.height)
    img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    pixels = img.load()
    points = [(x, y) for y in range(img.height) for x in range(img.width)]
    solid = [p for p in (pixels[xy] for xy in points) if p[3] > 128]
    if not solid:
        return
    dark = sum(1 for p in solid if _lum(p) < 90 and _chroma(p) < 40) / len(solid)
    light = sum(1 for p in solid if _lum(p) > 200 and _chroma(p) < 40) / len(solid)
    if dark >= 0.05 and light < 0.05:
        for xy in points:
            p = pixels[xy]
            w = max(0, min(1, (130 - _lum(p)) / 40)) * max(0, min(1, (60 - _chroma(p)) / 20))
            if w:
                pixels[xy] = tuple(round(c + (255 - c) * w) for c in p[:3]) + (p[3],)
    tile = Image.new('RGBA', CANVAS, (0, 0, 0, 0))
    tile.paste(img, ((CANVAS[0] - img.width) // 2, (CANVAS[1] - img.height) // 2))
    return tile


class StudioIcons:
    """ Icon files for the first two networks (tv) or studios (movie) of an item.
    The coloured studio pack's own icon is used when it has one, whatever the capitals of its file name (a skin that builds the
    name from TMDb's spelling misses those). Otherwise an icon is made from TMDb's logo and kept in the add-on's own folder.
    ready: property name and file. create(): makes the missing ones (download, so call it in a thread). """
    failed = {}  # class level: file name -> time, so a logo that cannot be read is not asked again at every focus change
    pack = {}  # class level: lower case file name -> file name in the pack, listed once
    busy = set()  # class level: logos being downloaded, so a slow image server is not asked twice for one

    @classmethod
    def get_pack(cls):
        if not cls.pack:
            import xbmcvfs
            cls.pack = {f.lower(): f for f in xbmcvfs.listdir(PACK)[1] if f.lower().endswith('.png')}
        return cls.pack

    def __init__(self, tmdb_type, infoproperties):
        self.ready, self.missing, self.folder = {}, {}, None
        base = BASENAMES.get(tmdb_type)
        if not base or not infoproperties:
            return
        pack = self.get_pack()
        if not pack:  # No pack (or it cannot be listed): leave the skin as it is rather than replace the pack's icons
            return
        sources = {}
        for x in (1, 2):
            prop = f'{base}.{x}.tileicon'
            own = pack.get(f'{infoproperties.get(f"{base}.{x}.name") or ""}.png'.lower())
            if own:
                self.ready[prop] = f'{PACK}{own}'
                continue
            logo = (infoproperties.get(f'{base}.{x}.icon') or '').rsplit('/', 1)[-1].rsplit('.', 1)[0]
            if logo:
                sources[prop] = logo
        if sources:
            self.find_made(sources)

    def find_made(self, sources):
        from tmdbhelper.lib.files.futils import make_path
        from tmdbhelper.lib.monitor.images import ImageFunctions
        import xbmcvfs
        self.folder = make_path(ImageFunctions.save_path.format(FOLDER))
        if not self.folder:
            return
        for prop, name in sources.items():
            path = f'{self.folder}{name}.png'
            if xbmcvfs.exists(path):
                self.ready[prop] = path
            elif time.time() - self.failed.get(name, 0) > RETRY_SECONDS:
                self.missing[prop] = (name, path)

    def create(self):
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.monitor.images import _imageopen, _saveimage
        import xbmcvfs
        for prop, (name, path) in self.missing.items():
            if name in self.busy:
                continue
            if xbmcvfs.exists(path):
                self.ready[prop] = path
                continue
            self.busy.add(name)
            temp = f'{path}.{time.time_ns()}.tmp'
            try:
                tile = make_tile(_imageopen(f'{SOURCE_PATH}{name}.png'))
                if not tile:
                    raise ValueError('empty logo')
                _saveimage(tile, temp)  # written beside it and renamed: Kodi must never read a half-written icon
                if not xbmcvfs.rename(temp, path) and not xbmcvfs.exists(path):
                    raise OSError('rename failed')
                self.ready[prop] = path
            except Exception as exc:
                self.failed[name] = time.time()
                kodi_log(f'Studio icon {name}: {exc!r}', 1)
            finally:
                self.busy.discard(name)
                if xbmcvfs.exists(temp):
                    xbmcvfs.delete(temp)
        return self.ready
