# Changelog

All notable changes to the HitPay Odoo Payment Gateway modules.

## Odoo 19.0

### payment_hitpay_subscription v19.0.0.2 - Jul 10, 2026
* Fixed webhook lifecycle synchronization, cleanup, and automatic recovery.
* Fixed webhook salt preservation and recovery when local webhook data is incomplete.
* Fixed webhook cleanup when provider credentials, environment, or state changes.
* Fixed module upgrades failing while updating payment method records.
* Fixed API errors displaying as generic Odoo server errors during provider configuration and payment processing.
* Fixed validation of malformed or incomplete HitPay API responses.
* Improved webhook API error handling with HTTP status-aware recovery.
* Improved stale and duplicate webhook cleanup.
* Improved sanitized API request and response logging.
* Improved recurring billing error handling and transaction response validation.
### pos_hitpay v19.0.0.2 - Oct 13, 2026
- Fixed the terminal still asking for a card after the payment is canceled in POS
- Fixed an empty error dialog when canceling a payment fails

### payment_hitpay_subscription v19.0.0.1 - Jul 03, 2026
* Initial release.
* Standalone HitPay Subscription payment provider for Odoo Enterprise.
* Secure payment tokenization.
* Automatic recurring subscription billing.
* Automatic webhook registration and cleanup.
* Secure webhook signature verification.
* Automatic payment method lifecycle management.
* Configurable recurring payment methods.
* Intelligent provider visibility during checkout.

### payment_hitpay v19.0.0.1 - Feb 20, 2026
- Initial release
- Ecommerce payment provider
- Compatible with POS Online Payment method as a payment provider

### pos_hitpay v19.0.0.1 - Feb 19, 2026
- Initial release

---

## Odoo 18.0

### [v18.0.0.4] - 2024

#### payment_hitpay v18.0.0.2
- Upgraded to be compatible with POS online payment method as a payment provider

#### pos_hitpay v18.0.0.4
- Fixed invalid webhook URL when used with POS online payment method
- Fixed conflict when both payment_hitpay and pos_hitpay addons are installed
- Upgraded to support multi-terminal/register usage
- Fixed bug when deleting/canceling payment line
- Added feature to delete payment request via HitPay API when canceling payment
- Backend refund feature upgraded
- New frontend POS checkout refund feature added

### [v18.0.0.0] - 2024
- Initial release for Odoo 18.0
- Added payment_hitpay module
- Added pos_hitpay module

---

## Odoo 17.0

### pos_hitpay v17.0.0.1 - Feb 18, 2026
- Initial release for Odoo 17.0

### [v17.0.0.1] - 2024
- Initial release for Odoo 17.0
- payment_hitpay module only (pos_hitpay not available for this version)
- Fixed neutralize.sql column name error (hitpay_api_salty → hitpay_api_salt)

---

## Odoo 16.0


### payment_hitpay v16.0.0.2 - Feb 19, 2026
- Removed drop-in codes since not required for the POS terminal.

### [v16.0.1.0] - 2023
- Initial release for Odoo 16.0
- Added payment_hitpay module
- Added pos_hitpay module
- Added channel parameter support
- Fixed image field not exist error

---

## Odoo 15.0

### [v15.0.1.0] - 2023
- Initial release for Odoo 15.0
- Added payment_hitpay module
- Added pos_hitpay module
- Added channel parameter support
