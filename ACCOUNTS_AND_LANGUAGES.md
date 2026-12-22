# Account access and beta language support

## Account flow
The entry screen now deliberately separates Sign in, Create account, Sign in with OTP and Reset password. New farmers verify a contact by OTP before creating a password (minimum 12, maximum 128 characters). Existing farmers may use password sign-in or OTP sign-in; existing passwordless farmers can use Reset password to set a password after OTP. Privileged staff retain separately provisioned OTP-only access. A password reset revokes previous sessions. Password hashes are salted, versioned scrypt digests in a separate credentials table; plaintext passwords are not stored. Rate limits, generic failed login messages, CSRF protection and server-side session expiry remain in place.

Endpoints: POST /api/v1/auth/password/setup (register/reset intent and OTP challenge), POST /api/v1/auth/password/login, PUT /api/v1/auth/language. For explicit OTP sign-in send existing_only=true to /api/v1/auth/otp/verify. Legacy clients can still use the previous passwordless flow. Database startup creates the two v3 tables without deleting v1/v2 records.

## Language coverage
All 22 Eighth Schedule languages plus English are selectable before sign-in and in farmer view. User preference persists per account and the requested language persists per booking. Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi, Odia, Assamese, Nepali, Urdu, Maithili, Konkani, Dogri, Sanskrit, Sindhi and English have the 53-key starter UI dictionary. Bodo, Kashmiri, Manipuri and Santali have partial starter dictionaries and explicitly fall back to English for missing labels. All translations are draft and require native-speaker linguistic validation; operator-entered terms, server error messages, some instructions and notifications remain English or the original entered language. The selected script is indicated by native language labels; Urdu, Kashmiri and Sindhi render right-to-left in the farmer/account UI. Other languages and dialects beyond the 22 scheduled languages are not yet included.

No promise is made that all Indian dialects or scripts are fully supported. The language pack is a starting point for the planned Andhra Pradesh pilot, not certified translation. Review with local communities, including fonts/glyphs, literacy, screen readers, script variants and translated programme terms before using real records.


## Shared phones and assisted booking
A verified phone or email is a unique account identifier, not proof of an independent farmer identity. Shared contacts therefore share sign-in, password reset and a single self-booking per offer. Do not share account passwords as a workaround. Operators can create distinct assisted bookings for each farmer using a separate opaque participant reference and human eligibility review; arrange in-person updates where appropriate. Independent identities on shared devices remain a pilot design limitation.

## Abuse protection
Password throttles are scoped to contact+IP (8), contact across IPs (64), IP (40) and globally (500) per 15 minutes. Distributed abuse can still exhaust the aggregate contact cap; OTP recovery is separate. Behind a proxy, configure exact trusted IPs as documented in the backend README; arbitrary client forwarding headers must not be accepted.
