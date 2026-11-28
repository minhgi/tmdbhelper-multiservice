from tmdbhelper.lib.addon.firstrun import apply_new_install_defaults


if __name__ == '__main__':
    apply_new_install_defaults()  # first: it looks for what an earlier run left, before anything here creates it
    from tmdbhelper.lib.monitor.service import ServiceMonitor
    ServiceMonitor().run()
