def user_key(request):
    """Clé par défaut : un compteur par utilisateur authentifié, les anonymes ne sont pas comptés."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    return f"user:{user.pk}"
