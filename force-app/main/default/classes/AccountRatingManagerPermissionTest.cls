/**
 * Proves that the Account_Rating_Manager permission set grants read and edit
 * on Account, and no broader access to it.
 */
@IsTest
private class AccountRatingManagerPermissionTest {
    private static final String PERMISSION_SET_NAME = 'Account_Rating_Manager';
    private static final String OBJECT_NAME = 'Account';

    @IsTest
    static void grantsReadAndEditOnAccount() {
        ObjectPermissions access = loadAccountAccess();

        Assert.isTrue(access.PermissionsRead, PERMISSION_SET_NAME + ' must grant read on Account');
        Assert.isTrue(access.PermissionsEdit, PERMISSION_SET_NAME + ' must grant edit on Account');
    }

    @IsTest
    static void accessIsLeastPrivilege() {
        ObjectPermissions access = loadAccountAccess();

        Assert.isFalse(access.PermissionsCreate, PERMISSION_SET_NAME + ' must not grant create on Account');
        Assert.isFalse(access.PermissionsDelete, PERMISSION_SET_NAME + ' must not grant delete on Account');
        Assert.isFalse(
            access.PermissionsViewAllRecords,
            PERMISSION_SET_NAME + ' must not grant view all records on Account'
        );
        Assert.isFalse(
            access.PermissionsModifyAllRecords,
            PERMISSION_SET_NAME + ' must not grant modify all records on Account'
        );
    }

    /**
     * Loads the Account permissions of the permission set. Fails the test when
     * the permission set is missing or has no access to Account.
     * @return The object permissions of the permission set on Account
     */
    private static ObjectPermissions loadAccountAccess() {
        List<ObjectPermissions> found = [
            SELECT
                PermissionsRead,
                PermissionsEdit,
                PermissionsCreate,
                PermissionsDelete,
                PermissionsViewAllRecords,
                PermissionsModifyAllRecords
            FROM ObjectPermissions
            WHERE Parent.Name = :PERMISSION_SET_NAME AND SobjectType = :OBJECT_NAME
        ];
        Assert.areEqual(1, found.size(), PERMISSION_SET_NAME + ' must exist and have one access record for Account');
        return found[0];
    }
}
