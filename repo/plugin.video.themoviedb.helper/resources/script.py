# Module: default
# Author: jurialmunkey
# License: GPL v.3 https://www.gnu.org/copyleft/gpl.html
if __name__ == '__main__':
    import sys
    from tmdbhelper.lib.script.router import Script
    try:
        Script(*sys.argv[1:]).router()
    finally:
        scache = sys.modules.get('tmdbhelper.lib.files.scache')  # not imported here: nothing to save if nothing used it
        if scache:
            scache.flush()
