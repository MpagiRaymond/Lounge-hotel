from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    UserCreationForm,
)

from .models import User

_TW_FIELD = (
    "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm "
    "text-slate-100 focus:border-[#D4B15D] focus:outline-none focus:ring-1 focus:ring-[#D4B15D]"
)


class LoungeAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", _TW_FIELD)


class GuestRegistrationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", _TW_FIELD)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.ROLE_GUEST
        if commit:
            user.save()
        return user


class GuestForcePasswordChangeForm(PasswordChangeForm):
    """Styled password change for guests replacing reception default password."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", _TW_FIELD)


class ReceptionGuestCreateForm(forms.ModelForm):
    """Reception creates a guest without choosing a password (fixed initial password + forced change)."""

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "phone")
        widgets = {
            "username": forms.TextInput(attrs={"class": _TW_FIELD}),
            "email": forms.EmailInput(attrs={"class": _TW_FIELD}),
            "first_name": forms.TextInput(attrs={"class": _TW_FIELD}),
            "last_name": forms.TextInput(attrs={"class": _TW_FIELD}),
            "phone": forms.TextInput(attrs={"class": _TW_FIELD}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = False
        self.fields["first_name"].required = False
        self.fields["last_name"].required = False
        self.fields["phone"].required = False

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.ROLE_GUEST
        user.set_password(User.RECEPTION_DESK_INITIAL_PASSWORD)
        user.password_change_required = True
        if commit:
            user.save()
        return user
