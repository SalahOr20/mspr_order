from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model
from rest_framework.authentication import get_authorization_header
import jwt
from django.conf import settings

class CustomJWTAuthentication(JWTAuthentication):
    """
    Custom JWT authentication that works with tokens from the client service
    """

    def authenticate(self, request):
        header = self.get_header(request)
        if header is None:
            return None

        raw_token = self.get_raw_token(header)
        if raw_token is None:
            return None

        validated_token = self.get_validated_token(raw_token)

        # Extract user_id from token
        user_id = validated_token.get('user_id')

        if user_id:
            # Create a simple user object with the ID from the token
            # This allows the order service to work with client service tokens
            user = type('User', (), {
                'id': user_id,
                'is_authenticated': True,
                'is_anonymous': False,
                'username': f'client_{user_id}',
                'email': validated_token.get('email', ''),
            })()
            return (user, validated_token)

        return None

    def get_validated_token(self, raw_token):
        """
        Validates the token and returns the validated token
        """
        try:
            # Decode the token using the same secret key as the client service
            payload = jwt.decode(
                raw_token,
                settings.SECRET_KEY,
                algorithms=['HS256']
            )
            return payload
        except jwt.ExpiredSignatureError:
            raise InvalidToken('Token has expired')
        except jwt.InvalidTokenError:
            raise InvalidToken('Token is invalid')
        except Exception as e:
            raise TokenError(f'Token validation failed: {str(e)}')
