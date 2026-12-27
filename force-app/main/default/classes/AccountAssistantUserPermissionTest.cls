/**
 * Proves what the Account_Assistant_User permission set grants and does not
 * grant, and that a minimum access user can create a follow-up Task only with it.
 * Tasks are counted right before and after the action, never after
 * Test.stopTest(), so that Tasks created asynchronously by other automation in
 * the org are not counted.
 */
@IsTest
private class AccountAssistantUserPermissionTest {
    private static final String PERMISSION_SET_NAME = 'Account_Assistant_User';
    private static final String PROFILE_NAME = 'Minimum Access - Salesforce';
    private static final String ADMIN_ACCOUNT = 'Assistant Admin Account';
    private static final String USER_ACCOUNT = 'Assistant User Account';
    private static final String SUBJECT = 'Ligar sobre renovacao';

    /** Field permissions retrieved from the org; the value is whether the field is editable. */
    private static final Map<String, Boolean> RETRIEVED_FIELDS = new Map<String, Boolean>{
        'Account.AnnualRevenue' => false,
        'Account.Industry' => false,
        'Account.Rating' => false,
        'Event.Description' => true,
        'Event.IsVisibleInSelfService' => true,
        'Event.Type' => true,
        'Event.WhatId' => true,
        'Event.WhoId' => true,
        'Task.ActivityDate' => true,
        'Task.Description' => true,
        'Task.IsVisibleInSelfService' => true,
        'Task.Type' => true,
        'Task.WhatId' => true,
        'Task.WhoId' => true
    };

    @TestSetup
    static void createAdminAccount() {
        insertAccount(new Account(Name = ADMIN_ACCOUNT));
    }

    @IsTest
    static void grantsAccessToFollowupAction() {
        Assert.isTrue(
            hasClassAccess('AgentCreateFollowupTask'),
            PERMISSION_SET_NAME + ' must grant access to AgentCreateFollowupTask'
        );
    }

    @IsTest
    static void grantsEditTasks() {
        Assert.isTrue(loadPermissionSet().PermissionsEditTask, PERMISSION_SET_NAME + ' must grant Edit Tasks');
    }

    @IsTest
    static void accountAccessIsReadOnly() {
        List<ObjectPermissions> found = [
            SELECT
                PermissionsRead,
                PermissionsCreate,
                PermissionsEdit,
                PermissionsDelete,
                PermissionsViewAllRecords,
                PermissionsModifyAllRecords
            FROM ObjectPermissions
            WHERE Parent.Name = :PERMISSION_SET_NAME AND SobjectType = 'Account'
        ];
        Assert.areEqual(1, found.size(), PERMISSION_SET_NAME + ' must exist and have one access record for Account');

        ObjectPermissions access = found[0];
        Assert.isTrue(access.PermissionsRead, PERMISSION_SET_NAME + ' must grant read on Account');
        Assert.isFalse(access.PermissionsCreate, PERMISSION_SET_NAME + ' must not grant create on Account');
        Assert.isFalse(access.PermissionsEdit, PERMISSION_SET_NAME + ' must not grant edit on Account');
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

    @IsTest
    static void keepsRetrievedPermissions() {
        Assert.isTrue(
            hasClassAccess('AgentAccountSearch'),
            PERMISSION_SET_NAME + ' must keep access to AgentAccountSearch'
        );
        Assert.isTrue(
            hasClassAccess('AgentRatingExplainer'),
            PERMISSION_SET_NAME + ' must keep access to AgentRatingExplainer'
        );

        Map<String, FieldPermissions> granted = new Map<String, FieldPermissions>();
        for (FieldPermissions permission : [
            SELECT Field, PermissionsRead, PermissionsEdit
            FROM FieldPermissions
            WHERE Parent.Name = :PERMISSION_SET_NAME
        ]) {
            granted.put(permission.Field, permission);
        }

        for (String fieldName : RETRIEVED_FIELDS.keySet()) {
            FieldPermissions permission = granted.get(fieldName);
            Assert.isNotNull(permission, fieldName + ' must keep its permission; found: ' + granted.keySet());
            Assert.isTrue(permission.PermissionsRead, fieldName + ' must stay readable');
            Assert.areEqual(
                RETRIEVED_FIELDS.get(fieldName),
                permission.PermissionsEdit,
                fieldName + ' must keep its retrieved edit access'
            );
        }
    }

    @IsTest
    static void grantsNoAdministrativePermission() {
        PermissionSet granted = loadPermissionSet();

        Assert.isFalse(granted.PermissionsViewAllData, PERMISSION_SET_NAME + ' must not grant View All Data');
        Assert.isFalse(granted.PermissionsModifyAllData, PERMISSION_SET_NAME + ' must not grant Modify All Data');
        Assert.isFalse(granted.PermissionsManageUsers, PERMISSION_SET_NAME + ' must not grant Manage Users');
        Assert.isFalse(
            granted.PermissionsCustomizeApplication,
            PERMISSION_SET_NAME + ' must not grant Customize Application'
        );
        Assert.isFalse(granted.PermissionsAuthorApex, PERMISSION_SET_NAME + ' must not grant Author Apex');
    }

    @IsTest
    static void assignedUserCreatesTask() {
        User assistantUser = createMinimumAccessUser(true);
        assertAccessComesOnlyFrom(assistantUser, new List<String>{ PERMISSION_SET_NAME });
        // Inserted after the assignment, because an owner needs Read on Account.
        Account owned = new Account(Name = USER_ACCOUNT, OwnerId = assistantUser.Id);
        insertAccount(owned);
        AgentCreateFollowupTask.Response res;

        Test.startTest();
        Integer tasksBefore = countTasks();
        System.runAs(assistantUser) {
            res = createOne(owned.Id);
        }
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(true, res.success, 'The user with the permission set must succeed: ' + res.message);
        Assert.areEqual(1, tasksCreated, 'Exactly one Task must be created');
        List<Task> found = [SELECT OwnerId, WhatId FROM Task WHERE Id = :res.taskId];
        Assert.areEqual(1, found.size(), 'The returned Id must be the one of the created Task');
        Assert.areEqual(assistantUser.Id, found[0].OwnerId, 'The Task must belong to the user who ran the action');
        Assert.areEqual(owned.Id, found[0].WhatId, 'The Task must be linked to the account');
    }

    @IsTest
    static void unassignedUserCreatesNothing() {
        Id accountId = [SELECT Id FROM Account WHERE Name = :ADMIN_ACCOUNT].Id;
        User limitedUser = createMinimumAccessUser(false);
        assertAccessComesOnlyFrom(limitedUser, new List<String>());
        AgentCreateFollowupTask.Response res;

        Test.startTest();
        Integer tasksBefore = countTasks();
        System.runAs(limitedUser) {
            res = createOne(accountId);
        }
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(false, res.success, 'The user without the permission set must be refused');
        Assert.isNull(res.taskId, 'A refused request must have no Task Id');
        Assert.areEqual(
            'You do not have permission to create tasks.',
            res.message,
            'The refusal must be about the missing permission to create tasks'
        );
        Assert.areEqual(0, tasksCreated, 'No Task may be created without the permission set');
    }

    /**
     * Checks that the permission set grants access to an Apex class. A direct
     * call inside System.runAs would not prove it: Apex does not enforce it there.
     * Fails the test when the class does not exist.
     * @param className Class without namespace
     * @return Whether the permission set grants access to the class
     */
    private static Boolean hasClassAccess(String className) {
        List<ApexClass> classes = [SELECT Id FROM ApexClass WHERE Name = :className AND NamespacePrefix = NULL];
        Assert.areEqual(1, classes.size(), 'The class ' + className + ' must exist');
        List<SetupEntityAccess> access = [
            SELECT Id
            FROM SetupEntityAccess
            WHERE
                Parent.Name = :PERMISSION_SET_NAME
                AND SetupEntityType = 'ApexClass'
                AND SetupEntityId = :classes[0].Id
        ];
        return !access.isEmpty();
    }

    /**
     * Loads the system permissions of the permission set. Fails the test when it is missing.
     * @return The permission set
     */
    private static PermissionSet loadPermissionSet() {
        List<PermissionSet> found = [
            SELECT
                PermissionsEditTask,
                PermissionsViewAllData,
                PermissionsModifyAllData,
                PermissionsManageUsers,
                PermissionsCustomizeApplication,
                PermissionsAuthorApex
            FROM PermissionSet
            WHERE Name = :PERMISSION_SET_NAME
        ];
        Assert.areEqual(1, found.size(), PERMISSION_SET_NAME + ' must exist');
        return found[0];
    }

    /**
     * Creates an active minimum access user without a role. Call it at most once
     * per test method: the org may have a single free license. System.runAs keeps
     * the setup records apart from the accounts, which avoids the mixed DML error.
     * @param withPermissionSet Whether to assign the permission set to the user
     * @return The inserted user
     */
    private static User createMinimumAccessUser(Boolean withPermissionSet) {
        User newUser = new User(
            FirstName = 'Assistant',
            LastName = 'Tester',
            Alias = 'assist',
            Email = 'account.assistant@example.com',
            Username = 'account.assistant.' +
                UserInfo.getOrganizationId() +
                '.' +
                System.currentTimeMillis() +
                '@example.com',
            ProfileId = [SELECT Id FROM Profile WHERE Name = :PROFILE_NAME].Id,
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            TimeZoneSidKey = 'America/New_York'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert newUser;
            if (withPermissionSet) {
                insert new PermissionSetAssignment(
                    AssigneeId = newUser.Id,
                    PermissionSetId = loadPermissionSet().Id
                );
            }
        }
        return newUser;
    }

    /**
     * Checks that the profile has no Edit Tasks and that the user has exactly
     * the given permission sets, so nothing else can explain the result.
     * @param assignee User to check
     * @param expectedNames Permission sets the user must have besides the profile
     */
    private static void assertAccessComesOnlyFrom(User assignee, List<String> expectedNames) {
        PermissionSet profilePermissions = [
            SELECT PermissionsEditTask
            FROM PermissionSet
            WHERE IsOwnedByProfile = TRUE AND ProfileId = :assignee.ProfileId
        ];
        Assert.isFalse(profilePermissions.PermissionsEditTask, 'This test needs a profile without Edit Tasks');

        List<String> assignedNames = new List<String>();
        for (PermissionSetAssignment assignment : [
            SELECT PermissionSet.Name
            FROM PermissionSetAssignment
            WHERE AssigneeId = :assignee.Id AND PermissionSet.IsOwnedByProfile = FALSE
        ]) {
            assignedNames.add(assignment.PermissionSet.Name);
        }
        Assert.areEqual(expectedNames, assignedNames, 'The user must have only the expected permission sets');
    }

    /**
     * Inserts an account even when a duplicate rule of the org would warn.
     * @param newAccount Account to insert
     */
    private static void insertAccount(Account newAccount) {
        Database.DMLOptions options = new Database.DMLOptions();
        options.DuplicateRuleHeader.allowSave = true;
        options.optAllOrNone = true;
        Database.insert(newAccount, options);
    }

    /**
     * Counts the Tasks the current user can see. Call it outside System.runAs.
     * @return The number of Tasks
     */
    private static Integer countTasks() {
        return [SELECT COUNT() FROM Task];
    }

    /**
     * Calls the action with one confirmed request.
     * @param accountId Account to follow up on
     * @return The only response
     */
    private static AgentCreateFollowupTask.Response createOne(Id accountId) {
        AgentCreateFollowupTask.Request req = new AgentCreateFollowupTask.Request();
        req.accountId = accountId;
        req.subject = SUBJECT;
        req.confirmed = true;
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ req }
        );
        Assert.areEqual(1, responses.size(), 'One request must get one response');
        return responses[0];
    }
}
