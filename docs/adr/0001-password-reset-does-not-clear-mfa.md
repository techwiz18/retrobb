# Password reset does not clear MFA

Resetting a password changes the password only. It never removes, disables or
bypasses MFA on the account, and the reset flow must not reveal whether the
account has MFA at all.

The obvious alternative — treating a reset as proof of ownership and clearing
the second factor — turns a compromised email inbox into full account takeover,
which is exactly the attack MFA exists to stop. A delayed bypass or
replacement-factor step in the reset flow has the same effect with extra
complexity, so neither is offered. A user who has lost every factor is
recovered by a super admin MFA reset, not by the password-reset flow.
