from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import Unit

User = get_user_model()


class UnitSerializer(serializers.ModelSerializer):
    user_count = serializers.SerializerMethodField()
    parent_nama = serializers.CharField(source='parent.nama', read_only=True, default=None)
    kategori_label = serializers.CharField(source='get_kategori_display', read_only=True)
    kepala_unit_nama = serializers.SerializerMethodField()

    class Meta:
        model  = Unit
        fields = [
            'id', 'nama', 'kategori', 'kategori_label',
            'parent', 'parent_nama',
            'kepala_unit', 'kepala_unit_nama',
            'is_active', 'created_at', 'updated_at', 'user_count'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_user_count(self, obj):
        return obj.users.filter(is_active=True).count()

    def get_kepala_unit_nama(self, obj):
        if obj.kepala_unit:
            return obj.kepala_unit.get_full_name() or obj.kepala_unit.username
        return None


class UserSerializer(serializers.ModelSerializer):
    role_label = serializers.CharField(source='get_role_display', read_only=True)
    unit_nama  = serializers.CharField(source='unit.nama', read_only=True)
    foto       = serializers.SerializerMethodField()
    is_approver = serializers.SerializerMethodField()
    aset_accessible_unit_ids = serializers.SerializerMethodField()
    can_handle_aset_perbaikan = serializers.SerializerMethodField()

    class Meta:
        model  = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'role', 'role_label', 'is_driver', 'is_it', 'is_keuangan', 'is_petty_cash_cashier',
            'akses_catatan_utang', 'akses_kas_besar', 'akses_reimbursement',
            'view_petty_cash', 'view_kas_besar', 'view_logistik',
            'is_logistik', 'is_akuntansi', 'is_sdm', 'is_aset_admin', 'is_aset_verifikator', 'akses_aset', 'unit', 'unit_nama',
            'foto', 'is_active', 'is_staff', 'is_superuser', 'date_joined', 'is_approver',
            'aset_accessible_unit_ids', 'can_handle_aset_perbaikan',
        ]
        read_only_fields = ['id', 'date_joined']

    def get_is_approver(self, obj):
        if obj.is_superuser or obj.role in ('direktur', 'wakil_direktur', 'manajer', 'kepala_seksi', 'koordinator'):
            return True
        return hasattr(obj, 'unit_yang_dipimpin') and obj.unit_yang_dipimpin.filter(is_active=True).exists()

    def get_aset_accessible_unit_ids(self, obj):
        from aset.serializers import get_aset_accessible_unit_ids
        return get_aset_accessible_unit_ids(obj)

    def get_can_handle_aset_perbaikan(self, obj):
        from aset.serializers import can_handle_aset_perbaikan
        return can_handle_aset_perbaikan(obj)

    def get_foto(self, obj):
        if not obj.foto:
            return None
        return obj.foto.url


class UserInputSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=6)

    class Meta:
        model  = User
        fields = [
            'username', 'email', 'first_name', 'last_name',
            'role', 'is_driver', 'is_it', 'is_keuangan', 'is_petty_cash_cashier',
            'akses_catatan_utang', 'akses_kas_besar', 'akses_reimbursement',
            'view_petty_cash', 'view_kas_besar', 'view_logistik',
            'is_logistik', 'is_akuntansi', 'is_sdm', 'is_aset_admin', 'is_aset_verifikator', 'akses_aset', 'unit', 'is_active', 'password', 'foto',
        ]

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        if not password:
            raise serializers.ValidationError({'password': 'Password wajib diisi saat membuat akun.'})
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class UserPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(min_length=6)


class SelfProfileUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class SelfChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(required=True, write_only=True, min_length=6)
    confirm_password = serializers.CharField(required=True, write_only=True, min_length=6)

    def validate_current_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError('Password saat ini tidak sesuai.')
        return value

    def validate(self, data):
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError({'confirm_password': 'Konfirmasi password baru tidak cocok.'})
        if data['new_password'] == data['current_password']:
            raise serializers.ValidationError({'new_password': 'Password baru tidak boleh sama dengan password saat ini.'})
        return data
