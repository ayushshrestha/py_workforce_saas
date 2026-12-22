from django.core import signing
from .models import PendingEmailChange
from django.db import transaction
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import (
    urlsafe_base64_decode,
    urlsafe_base64_encode,
)
from rest_framework import serializers
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False
    )

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        user = authenticate(
            request=self.context.get("request"),
            email=email,
            password=password,
        )

        if not user:
            raise serializers.ValidationError(
                "Invalid email or password."
            )

        if not user.is_active:
            raise serializers.ValidationError(
                "This account is inactive."
            )

        attrs["user"] = user
        return attrs

class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    confirm_new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate_current_password(self, value):
        user = self.context["request"].user

        if not user.check_password(value):
            raise serializers.ValidationError(
                "Current password is incorrect."
            )

        return value

    def validate_new_password(self, value):
        validate_password(
            value,
            user=self.context["request"].user,
        )
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_new_password"]:
            raise serializers.ValidationError({
                "confirm_new_password": "New passwords do not match."
            })

        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user

        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])

        outstanding_tokens = OutstandingToken.objects.filter(
            user=user,
        )

        for token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(token=token)

        return user

def send_verification_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    verification_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}"
        f"/verify-email?uid={uid}&token={token}"
    )

    send_mail(
        subject="Verify your Workforce SaaS email",
        message=(
            "Welcome to Workforce SaaS!\n\n"
            "Please verify your email address using this link:\n"
            f"{verification_url}\n\n"
            "If you did not create this account, ignore this email."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


class EmailVerificationSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()

    def validate(self, attrs):
        try:
            uid = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = get_user_model().objects.get(pk=uid)
        except (
            ValueError,
            TypeError,
            OverflowError,
            get_user_model().DoesNotExist,
        ):
            raise serializers.ValidationError({
                "token": "Invalid or expired verification link."
            })

        if user.is_active or not default_token_generator.check_token(
            user,
            attrs["token"],
        ):
            raise serializers.ValidationError({
                "token": "Invalid or expired verification link."
            })

        attrs["user"] = user
        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        user.is_active = True
        user.save(update_fields=["is_active"])

        return user


class ResendVerificationEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return value.strip().lower()

    def save(self, **kwargs):
        email = self.validated_data["email"]

        user = get_user_model().objects.filter(
            email__iexact=email,
            is_active=False,
        ).first()

        if user:
            transaction.on_commit(
                lambda: send_verification_email(user),
                robust=True,
            )

class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return value.strip().lower()

    def save(self, **kwargs):
        email = self.validated_data["email"]

        user = get_user_model().objects.filter(
            email__iexact=email,
            is_active=True,
        ).first()

        if user and user.has_usable_password():
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            reset_url = (
                f"{settings.FRONTEND_URL.rstrip('/')}"
                f"/reset-password?uid={uid}&token={token}"
            )

            send_mail(
                subject="Reset your Workforce SaaS password",
                message=(
                    "We received a request to reset your password.\n\n"
                    f"Reset your password using this link:\n{reset_url}\n\n"
                    "If you did not request this, ignore this email."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    confirm_new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        try:
            uid = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = get_user_model().objects.get(pk=uid)
        except (
            ValueError,
            TypeError,
            OverflowError,
            get_user_model().DoesNotExist,
        ):
            raise serializers.ValidationError(
                {"token": "Invalid or expired password reset link."}
            )

        if not user.is_active or not default_token_generator.check_token(
            user,
            attrs["token"],
        ):
            raise serializers.ValidationError(
                {"token": "Invalid or expired password reset link."}
            )

        if attrs["new_password"] != attrs["confirm_new_password"]:
            raise serializers.ValidationError({
                "confirm_new_password": "New passwords do not match."
            })

        validate_password(attrs["new_password"], user=user)

        attrs["user"] = user
        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]

        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])

        outstanding_tokens = OutstandingToken.objects.filter(
            user=user,
        )

        for token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(token=token)

        return user

class ChangeEmailRequestSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    new_email = serializers.EmailField()

    def validate_new_email(self, value):
        value = value.strip().lower()
        user = self.context["request"].user

        if value == user.email.lower():
            raise serializers.ValidationError(
                "This is already your current email address."
            )

        if get_user_model().objects.filter(
            email__iexact=value
        ).exists():
            raise serializers.ValidationError(
                "An account with this email already exists."
            )

        if PendingEmailChange.objects.filter(
            new_email__iexact=value
        ).exclude(user=user).exists():
            raise serializers.ValidationError(
                "This email is already pending verification."
            )

        return value

    def validate(self, attrs):
        user = self.context["request"].user

        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({
                "current_password": "Current password is incorrect."
            })

        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user
        new_email = self.validated_data["new_email"]

        PendingEmailChange.objects.update_or_create(
            user=user,
            defaults={"new_email": new_email},
        )

        token = signing.dumps(
            {
                "user_id": str(user.pk),
                "new_email": new_email,
            },
            salt="accounts.change_email",
        )

        verification_url = (
            f"{settings.FRONTEND_URL.rstrip('/')}"
            f"/verify-email-change?token={token}"
        )

        transaction.on_commit(
            lambda: send_mail(
                subject="Verify your new Workforce SaaS email",
                message=(
                    "You requested to change your email address.\n\n"
                    "Verify your new email using this link:\n"
                    f"{verification_url}\n\n"
                    "If you did not request this change, ignore this email."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[new_email],
                fail_silently=False,
            ),
            robust=True,
        )

class ChangeEmailConfirmSerializer(serializers.Serializer):
    token = serializers.CharField()

    def validate(self, attrs):
        try:
            data = signing.loads(
                attrs["token"],
                salt="accounts.change_email",
                max_age=60 * 60,
            )
        except signing.SignatureExpired:
            raise serializers.ValidationError({
                "token": "This email verification link has expired."
            })
        except signing.BadSignature:
            raise serializers.ValidationError({
                "token": "Invalid email verification link."
            })

        user_id = data.get("user_id")
        new_email = data.get("new_email")

        try:
            user = get_user_model().objects.get(
                pk=user_id,
                is_active=True,
            )
        except (get_user_model().DoesNotExist, ValueError, TypeError):
            raise serializers.ValidationError({
                "token": "Invalid email verification link."
            })

        pending = PendingEmailChange.objects.filter(
            user=user,
            new_email=new_email,
        ).first()

        if not pending:
            raise serializers.ValidationError({
                "token": "This email change request is no longer valid."
            })

        if get_user_model().objects.filter(
            email__iexact=new_email
        ).exclude(pk=user.pk).exists():
            raise serializers.ValidationError({
                "token": "This email address is already in use."
            })

        attrs["user"] = user
        attrs["new_email"] = new_email
        attrs["pending"] = pending

        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        new_email = self.validated_data["new_email"]
        pending = self.validated_data["pending"]

        user.email = new_email
        user.save(update_fields=["email"])

        pending.delete()

        outstanding_tokens = OutstandingToken.objects.filter(
            user=user,
        )

        for token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(token=token)

        return user