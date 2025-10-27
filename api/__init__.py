#!/usr/bin/env python
# encoding: utf-8

import logging

from api import settings
from api.db.init_data import init_web_data
from api.utils import show_configs
from api.utils.log_utils import initRootLogger

initRootLogger("iopen-xjz")

logging.info(r"""
 _____ ____  _____ _____ _   _      __  __   _    ____  
|_   _|  _ \| ____|  ___| \ | |    \ \/ /  / \  |  _ \ 
  | | | |_) |  _| | |_  |  \| |     \  /  / _ \ | |_) |
  | | |  __/| |___|  _| | |\  |     /  \ / ___ \|  _ < 
  |_| |_|   |_____|_|   |_| \_|    /_/\_\\_/   \\_| \_\\
                                                          
""")

logging.info(
    f'project base: {utils.file_utils.get_project_base_directory()}'
)

show_configs()
settings.init_settings()
init_web_data()
