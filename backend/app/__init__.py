import pandas as pd

# Copy-on-write: a cleaned DataFrame shares every column it didn't change
# with the original upload, and no request can alter a frame another request
# is reading. Both matter once datasets are cached and served to many users.
pd.options.mode.copy_on_write = True
