from apps.accounts.serializers import send_verification_email
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from .models import Organization, Membership, Branch

User = get_user_model()


class OrganizationRegistrationSerializer(serializers.Serializer):
    organization_name = serializers.CharField(max_length=200)
    owner_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_email(self, value):
        value = value.strip().lower()

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "An account with this email already exists."
            )

        return value

    @transaction.atomic
    def create(self, validated_data):
        organization_name = validated_data["organization_name"]
        owner_name = validated_data["owner_name"]
        email = validated_data["email"]
        password = validated_data["password"]

        user = User.objects.create_user(
            email=email,
            password=password,
            first_name=owner_name,
            is_active=False,
        )

        organization = Organization.objects.create(
            name=organization_name,
            created_by=user,
        )

        Membership.objects.create(
            organization=organization,
            user=user,
            role=Membership.Role.OWNER,
        )


        transaction.on_commit(
            lambda: send_verification_email(user),
            robust=True,
        )

        return {
            "user": user,
            "organization": organization,
        }

    def validate_organization_name(self, value):
        organization_slug = slugify(value)

        if not organization_slug:
            raise serializers.ValidationError(
                "Please provide a valid organization name."
            )

        if Organization.objects.filter(slug=organization_slug).exists():
            raise serializers.ValidationError(
                "An organization with a similar name already exists."
            )

        return value

    def validate_owner_name(self, value):
        value = " ".join(value.split())

        allowed_punctuation = {" ", "-", "'", "’", "."}

        if not any(character.isalpha() for character in value):
            raise serializers.ValidationError(
                "Please enter a valid owner name."
            )

        if any(
            not (
                character.isalpha()
                or character in allowed_punctuation
            )
            for character in value
        ):
            raise serializers.ValidationError(
                "Owner name can only contain letters, spaces, hyphens, apostrophes, and periods."
            )

        return value

    def validate(self, attrs):
        candidate_user = User(
            email=attrs.get("email"),
            first_name=attrs.get("owner_name"),
        )

        try:
            validate_password(
                attrs.get("password"),
                user=candidate_user,
            )
        except DjangoValidationError as error:
            raise serializers.ValidationError({
                "password": error.messages
            })

        return attrs


class BranchSerializer(serializers.ModelSerializer):

    class Meta:
        model = Branch
        fields = [
            "id",
            "name",
            "code",
            "address",
            "city",
            "state",
            "country",
            "phone",
            "email",
            "is_active",
        ]

        read_only_fields = ["id"]

    def validate_code(self, value):
        organization = self.context.get("organization")

        duplicate = Branch.objects.filter(
            organization=organization,
            code__iexact=value.strip(),
        )

        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)

        if duplicate.exists():
            raise serializers.ValidationError(
                "This branch code already exists in this organization."
            )

        return value.strip()
