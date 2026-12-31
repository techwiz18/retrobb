<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\DataExport;
use RetroBB\Core\Guard;
use RetroBB\Models\User;

/** "Download my data" (spec #184): a direct JSON download, never emailed. */
class ExportController
{
    public function download(): void
    {
        Guard::requireLogin('/settings/profile');
        Guard::csrf('/settings/profile');
        $me = User::find((int) Auth::user()['id']);
        if (!$me) {
            Guard::flashThenReturn('/settings/profile', 'Your account could not be found.');
        }
        // A stolen session must not walk away with the member's data: the
        // factor first (unenrolled members have nothing to prove), then the password.
        MfaController::requireRecent('/settings/profile');
        $confirm = AuthController::confirmPassword($me, (string) ($_POST['password'] ?? ''));
        if ($confirm === 'blocked') {
            Guard::flashThenReturn('/settings/profile', 'Too many attempts. Wait a few minutes and try again.');
        }
        if ($confirm !== 'ok') {
            Guard::flashThenReturn('/settings/profile', 'Enter your current password to download your data.');
        }
        $id = (int) $me['id'];
        if (!DataExport::claim($id)) {
            Guard::flashThenReturn('/settings/profile', 'You can download your data once every 24 hours. Try again later.');
        }
        try {
            $json = DataExport::encode(DataExport::build($id));
        } catch (\Throwable $t) {
            error_log('RetroBB data export for member ' . $id . ' failed: ' . $t->getMessage());
            DataExport::release($id, $me['last_export_at'] ?? null);
            Guard::flashThenReturn('/settings/profile', 'Your data could not be exported. Please try again.');
        }
        header('Content-Type: application/json; charset=utf-8');
        header('Content-Disposition: attachment; filename="retrobb-data-' . date('Ymd') . '.json"');
        header('Cache-Control: no-store');
        header('X-Content-Type-Options: nosniff');
        echo $json;
    }
}
