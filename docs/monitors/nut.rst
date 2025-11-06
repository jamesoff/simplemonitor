nut - NUT UPS status
^^^^^^^^^^^^^^^^^^^^

Uses an existing and configured ``NUT`` (Network UPS Tools) installation to check the UPS status. Requires ``upsc`` to be installed and configured on the host, and on the PATH.

.. confval:: ups

    :type: string
    :required: true

    the name of the configured UPS, either something like ``ups`` or ``ups@host``
