"""An embedded SuperTokens core for Lemma Desktop (``AUTH_CORE=embedded``).

SuperTokens has three layers: the browser SDK, the backend SDK
(`supertokens_python`, with Lemma's recipe overrides) and the Core, a Java
service with its own database. This package replaces only the Core, by
answering the part of its HTTP API (CDI 5.4) that Lemma's recipes call. The
backend SDK, cookies, the frontend and every client run unchanged.

It exists so Lemma Desktop can run without the Core container. Every other
deployment keeps SuperTokens Core, the default. ``app.py`` is the surface,
``sessions.py`` the token-rotation scheme, ``crypto.py`` the keys.
"""
