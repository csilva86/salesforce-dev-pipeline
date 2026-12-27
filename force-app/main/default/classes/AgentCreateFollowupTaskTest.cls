/**
 * Proves that AgentCreateFollowupTask creates one Task per confirmed and valid
 * request, in user mode, and refuses the others with a clear message.
 * Tasks are counted right before and after the action, never after
 * Test.stopTest(), so that Tasks created asynchronously by other automation in
 * the org are not counted.
 */
@IsTest
private class AgentCreateFollowupTaskTest {
    private static final Integer BULK_SIZE = 200;
    private static final Integer BULK_KINDS = 5;
    private static final Integer BULK_ACCOUNT_COUNT = 40;
    private static final String MAIN_ACCOUNT = 'Follow-up Main';
    private static final String SUBJECT = 'Ligar sobre renovacao';
    private static final String CONFIRM_FIRST = 'the rep must confirm first';
    private static final String NOT_FOUND = 'not found or is not accessible';

    @TestSetup
    static void createAccounts() {
        // Kept small (41 accounts): an org may have an Account trigger that makes one
        // future call per inserted account, and a transaction allows only 50.
        List<Account> accounts = new List<Account>{ new Account(Name = MAIN_ACCOUNT) };
        for (Integer i = 0; i < BULK_ACCOUNT_COUNT; i++) {
            accounts.add(new Account(Name = 'Bulk ' + String.valueOf(i).leftPad(2, '0')));
        }
        insertAccounts(accounts);
    }

    @IsTest
    static void confirmedRequestCreatesTask() {
        Id accountId = findAccount().Id;
        // The due date is literal, so the current date is fixed before it.
        AgentCreateFollowupTask.currentDate = Date.newInstance(2027, 1, 1);
        AgentCreateFollowupTask.Request req = newRequest(accountId, SUBJECT);
        req.dueDate = Date.newInstance(2027, 1, 15);
        req.description = 'Falar com o comprador';

        Test.startTest();
        Integer tasksBefore = countTasks();
        AgentCreateFollowupTask.Response res = createOne(req);
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        assertCreated(res);
        Assert.areEqual(1, tasksCreated, 'Exactly one Task must be created');
        Task created = findTask(res.taskId);
        Assert.areEqual(SUBJECT, created.Subject, 'The Task must have the requested subject');
        Assert.areEqual(accountId, created.WhatId, 'The Task must be linked to the account');
        Assert.areEqual(UserInfo.getUserId(), created.OwnerId, 'The Task must belong to the running user');
        Assert.areEqual('Not Started', created.Status, 'The Task must not be started');
        Assert.areEqual('Normal', created.Priority, 'The Task must have normal priority');
        Assert.areEqual(Date.newInstance(2027, 1, 15), created.ActivityDate, 'The requested due date must be used');
        Assert.areEqual('Falar com o comprador', created.Description, 'The description must be saved');
    }

    @IsTest
    static void blankDueDateDefaultsToThreeDays() {
        Id accountId = findAccount().Id;

        Test.startTest();
        AgentCreateFollowupTask.Response res = createOne(newRequest(accountId, SUBJECT));
        Test.stopTest();

        assertCreated(res);
        Assert.areEqual(
            Date.today().addDays(3),
            findTask(res.taskId).ActivityDate,
            'Without a due date the Task must be due three days from today'
        );
    }

    @IsTest
    static void unconfirmedRequestCreatesNothing() {
        Id accountId = findAccount().Id;
        AgentCreateFollowupTask.Request refused = newRequest(accountId, SUBJECT);
        refused.confirmed = false;
        AgentCreateFollowupTask.Request blank = newRequest(accountId, SUBJECT);
        blank.confirmed = null;

        Test.startTest();
        Integer tasksBefore = countTasks();
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ refused, blank }
        );
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(2, responses.size(), 'Each request must get a response');
        assertRefused(responses[0], CONFIRM_FIRST);
        assertRefused(responses[1], CONFIRM_FIRST);
        Assert.areEqual(0, tasksCreated, 'No Task may be created without confirmation');
    }

    @IsTest
    static void invalidSubjectOrDueDateIsRefused() {
        Id accountId = findAccount().Id;
        AgentCreateFollowupTask.Request pastDue = newRequest(accountId, SUBJECT);
        pastDue.dueDate = Date.today().addDays(-1);
        AgentCreateFollowupTask.Request dueToday = newRequest(accountId, SUBJECT);
        dueToday.dueDate = Date.today();
        String longestSubject = 'a'.repeat(255);

        Test.startTest();
        Integer tasksBefore = countTasks();
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{
                newRequest(accountId, '   '),
                newRequest(accountId, null),
                newRequest(accountId, 'a'.repeat(256)),
                pastDue,
                newRequest(accountId, longestSubject),
                dueToday
            }
        );
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(6, responses.size(), 'Each request must get a response');
        assertRefused(responses[0], 'subject is required');
        assertRefused(responses[1], 'subject is required');
        assertRefused(responses[2], 'subject is longer than 255');
        assertRefused(responses[3], 'due date is in the past');
        assertCreated(responses[4]);
        assertCreated(responses[5]);
        Assert.areEqual(2, tasksCreated, 'Only the two boundary requests may create a Task');
        Assert.areEqual(longestSubject, findTask(responses[4].taskId).Subject, '255 characters must be saved whole');
        Assert.areEqual(Date.today(), findTask(responses[5].taskId).ActivityDate, 'A due date of today is allowed');
    }

    @IsTest
    static void unreadableOrUnknownAccountIsRefused() {
        Assert.areEqual(
            'None',
            [SELECT DefaultAccountAccess FROM Organization].DefaultAccountAccess,
            'This test needs the Account organization-wide default to be Private'
        );
        Id privateId = findAccount().Id;
        User standardUser = createUser('Standard User');
        Account owned = new Account(Name = 'Owned By User');
        List<AgentCreateFollowupTask.Response> responses;

        Test.startTest();
        Integer tasksBefore = countTasks();
        System.runAs(standardUser) {
            insertAccounts(new List<Account>{ owned });
            responses = AgentCreateFollowupTask.create(
                new List<AgentCreateFollowupTask.Request>{
                    newRequest(privateId, SUBJECT),
                    newRequest(unknownAccountId(1), SUBJECT),
                    newRequest(owned.Id, SUBJECT)
                }
            );
        }
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(3, responses.size(), 'Each request must get a response');
        assertRefused(responses[0], NOT_FOUND);
        assertRefused(responses[1], NOT_FOUND);
        assertCreated(responses[2]);
        Assert.areEqual(1, tasksCreated, 'Only the account the user can read may get a Task');
        Task created = findTask(responses[2].taskId);
        Assert.areEqual(owned.Id, created.WhatId, 'The Task must be linked to the account of the user');
        Assert.areEqual(standardUser.Id, created.OwnerId, 'The Task must belong to the user who ran the action');
    }

    @IsTest
    static void userWithoutTaskPermissionGetsMessage() {
        Id accountId = findAccount().Id;
        User limitedUser = createUser('Minimum Access - Salesforce');
        PermissionSet profilePermissions = [
            SELECT PermissionsEditTask
            FROM PermissionSet
            WHERE IsOwnedByProfile = TRUE AND ProfileId = :limitedUser.ProfileId
        ];
        Assert.isFalse(profilePermissions.PermissionsEditTask, 'This test needs a profile without Edit Tasks');
        AgentCreateFollowupTask.Response res;

        Test.startTest();
        Integer tasksBefore = countTasks();
        System.runAs(limitedUser) {
            res = createOne(newRequest(accountId, SUBJECT));
        }
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        assertRefused(res, 'permission to create tasks');
        Assert.areEqual(0, tasksCreated, 'A user without the permission may not create a Task');
    }

    @IsTest
    static void accessIsInUserModeAndOnlyTasksChange() {
        String source = loadSourceWithoutComments();
        assertOneUserModeQuery(source);
        assertOneUserModeInsert(source);
        Account original = findAccount();

        Test.startTest();
        Integer rowsBefore = Limits.getDmlRows();
        AgentCreateFollowupTask.Response res = createOne(newRequest(original.Id, SUBJECT));
        Integer rowsChanged = Limits.getDmlRows() - rowsBefore;
        Account current = findAccount();
        Test.stopTest();

        assertCreated(res);
        Assert.areEqual(1, rowsChanged, 'The Task must be the only record written');
        Assert.areEqual(original.SystemModstamp, current.SystemModstamp, 'The account must not be changed');
    }

    @IsTest
    static void bulkRequestsUseOneQueryAndOneDml() {
        List<Account> accounts = [SELECT Id FROM Account WHERE Name LIKE 'Bulk %' ORDER BY Name];
        Assert.areEqual(BULK_ACCOUNT_COUNT, accounts.size(), 'The setup must have inserted the bulk accounts');
        // Of each five requests in a row, only the first is valid.
        List<AgentCreateFollowupTask.Request> requests = new List<AgentCreateFollowupTask.Request>();
        for (Integer i = 0; i < BULK_SIZE; i++) {
            requests.add(newBulkRequest(i, accounts[i / BULK_KINDS].Id));
        }

        Test.startTest();
        Integer tasksBefore = countTasks();
        Integer queriesBefore = Limits.getQueries();
        Integer dmlBefore = Limits.getDmlStatements();
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(requests);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Integer dmlUsed = Limits.getDmlStatements() - dmlBefore;
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(1, queriesUsed, 'All requests must share a single query');
        Assert.areEqual(1, dmlUsed, 'All requests must share a single DML statement');
        Assert.areEqual(200, responses.size(), 'Each of the 200 requests must get a response');
        Assert.areEqual(BULK_ACCOUNT_COUNT, tasksCreated, 'Only the valid requests may create a Task');

        Map<Id, Task> tasksById = new Map<Id, Task>(
            [SELECT Id, Subject, WhatId FROM Task WHERE Subject LIKE 'Bulk follow-up %']
        );
        List<String> problems = new List<String>{
            null,
            CONFIRM_FIRST,
            'subject is required',
            'due date is in the past',
            NOT_FOUND
        };
        for (Integer i = 0; i < BULK_SIZE; i++) {
            Integer kind = Math.mod(i, BULK_KINDS);
            if (kind != 0) {
                assertRefused(responses[i], problems[kind]);
                continue;
            }
            assertCreated(responses[i]);
            Task created = tasksById.get(responses[i].taskId);
            Assert.isNotNull(created, 'Response ' + i + ' must have the Id of a created Task');
            Assert.areEqual(requests[i].subject, created.Subject, 'Response ' + i + ' must match its own request');
            Assert.areEqual(requests[i].accountId, created.WhatId, 'Task ' + i + ' must be on its own account');
        }
    }

    @IsTest
    static void failedInsertDoesNotAffectOthers() {
        Id accountId = findAccount().Id;
        AgentCreateFollowupTask.Request tooLong = newRequest(accountId, 'Too long');
        tooLong.description = 'a'.repeat(32001);

        Test.startTest();
        Integer tasksBefore = countTasks();
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ tooLong, newRequest(accountId, SUBJECT) }
        );
        Integer tasksCreated = countTasks() - tasksBefore;
        Test.stopTest();

        Assert.areEqual(2, responses.size(), 'Each request must get a response');
        assertRefused(responses[0], 'could not be created: ');
        assertCreated(responses[1]);
        Assert.areEqual(1, tasksCreated, 'The valid request must succeed next to the failed one');
        Assert.areEqual(SUBJECT, findTask(responses[1].taskId).Subject, 'The Task must be the one of the valid request');
    }

    @IsTest
    static void nothingValidRunsNoQueryOrDml() {
        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        Integer dmlBefore = Limits.getDmlStatements();
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ null, newRequest(null, SUBJECT) }
        );
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Integer dmlUsed = Limits.getDmlStatements() - dmlBefore;
        Test.stopTest();

        Assert.areEqual(2, responses.size(), 'Each request must get a response, a null one included');
        assertRefused(responses[0], CONFIRM_FIRST);
        assertRefused(responses[1], 'account is required');
        Assert.areEqual(0, queriesUsed, 'No query may run when no request is valid');
        Assert.areEqual(0, dmlUsed, 'No DML may run when no request is valid');
    }

    @IsTest
    static void invocableAnnotationsAreDescribed() {
        String source = loadSourceWithoutComments();

        List<String> describedKinds = new List<String>();
        String confirmedAttributes;
        // Quoted texts are consumed whole, so a parenthesis inside one does not end the annotation.
        Matcher annotation = Pattern.compile(
                '(?i)@Invocable(Method|Variable)\\s*\\(((?:[^\')]++|\'(?:[^\'\\\\]++|\\\\.)*+\')*+)\\)\\s*public\\s+(?:static\\s+)?[\\w<>.]+\\s+(\\w+)'
            )
            .matcher(source);
        while (annotation.find()) {
            describedKinds.add(annotation.group(1).toLowerCase());
            String attributes = annotation.group(2);
            Assert.isTrue(hasText(attributes, 'label'), 'The label must not be empty: ' + annotation.group());
            Assert.isTrue(
                hasText(attributes, 'description'),
                'The description must not be empty: ' + annotation.group()
            );
            if (annotation.group(3) == 'confirmed') {
                confirmedAttributes = attributes;
            }
        }

        describedKinds.sort();
        Assert.areEqual(
            'method' + ',variable'.repeat(8),
            String.join(describedKinds, ','),
            'The one invocable method, the five inputs and the three outputs must be described'
        );
        Assert.areEqual(
            source.toLowerCase().countMatches('@invocable'),
            describedKinds.size(),
            'Every invocable annotation must have attributes'
        );
        Assert.isNotNull(confirmedAttributes, 'The confirmed input must be invocable');
        Assert.isTrue(
            confirmedAttributes.containsIgnoreCase('must ask the rep before setting it to true'),
            'The confirmed input must tell the agent to ask the rep first: ' + confirmedAttributes
        );
    }

    /**
     * Inserts accounts even when a duplicate rule of the org would warn.
     * @param accounts Accounts to insert
     */
    private static void insertAccounts(List<Account> accounts) {
        Database.DMLOptions options = new Database.DMLOptions();
        options.DuplicateRuleHeader.allowSave = true;
        options.optAllOrNone = true;
        Database.insert(accounts, options);
    }

    /**
     * Creates an active user without a role. Call it at most once per test
     * method, before any other DML: the org may have a single free license.
     * @param profileName Profile of the user
     * @return The inserted user
     */
    private static User createUser(String profileName) {
        User newUser = new User(
            FirstName = 'Followup',
            LastName = 'Tester',
            Alias = 'followup',
            Email = 'agent.followup@example.com',
            Username = 'agent.followup.' +
                UserInfo.getOrganizationId() +
                '.' +
                System.currentTimeMillis() +
                '@example.com',
            ProfileId = [SELECT Id FROM Profile WHERE Name = :profileName].Id,
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            TimeZoneSidKey = 'America/New_York'
        );
        insert newUser;
        return newUser;
    }

    /**
     * Reads the main account of the setup.
     * @return The account
     */
    private static Account findAccount() {
        return [SELECT Id, SystemModstamp FROM Account WHERE Name = :MAIN_ACCOUNT];
    }

    /**
     * Reads a Task.
     * @param taskId Id of the Task
     * @return The Task
     */
    private static Task findTask(Id taskId) {
        return [
            SELECT Subject, WhatId, OwnerId, Status, Priority, ActivityDate, Description
            FROM Task
            WHERE Id = :taskId
        ];
    }

    /**
     * Counts the Tasks the current user can see. Call it outside System.runAs.
     * @return The number of Tasks
     */
    private static Integer countTasks() {
        return [SELECT COUNT() FROM Task];
    }

    /**
     * Builds a valid Account Id that no record has.
     * @param index Number that makes the Id unique; greater than zero
     * @return The Id
     */
    private static Id unknownAccountId(Integer index) {
        String keyPrefix = Account.SObjectType.getDescribe(SObjectDescribeOptions.DEFERRED).getKeyPrefix();
        return Id.valueOf(keyPrefix + String.valueOf(index).leftPad(12, '0'));
    }

    /**
     * Builds a confirmed request without due date or description.
     * @param accountId Account to follow up on; may be null
     * @param subject Subject of the Task; may be null
     * @return The request
     */
    private static AgentCreateFollowupTask.Request newRequest(Id accountId, String subject) {
        AgentCreateFollowupTask.Request req = new AgentCreateFollowupTask.Request();
        req.accountId = accountId;
        req.subject = subject;
        req.confirmed = true;
        return req;
    }

    /**
     * Builds a request of the bulk test. Its position decides whether it is valid,
     * unconfirmed, without subject, past due or for an unknown account.
     * @param index Position of the request
     * @param accountId Account to use unless the position asks for an unknown one
     * @return The request
     */
    private static AgentCreateFollowupTask.Request newBulkRequest(Integer index, Id accountId) {
        AgentCreateFollowupTask.Request req = newRequest(
            accountId,
            'Bulk follow-up ' + String.valueOf(index).leftPad(3, '0')
        );
        switch on Math.mod(index, BULK_KINDS) {
            when 1 {
                req.confirmed = false;
            }
            when 2 {
                req.subject = '';
            }
            when 3 {
                req.dueDate = Date.today().addDays(-1);
            }
            when 4 {
                req.accountId = unknownAccountId(index);
            }
        }
        return req;
    }

    /**
     * Calls the action with one request.
     * @param req The request
     * @return The only response
     */
    private static AgentCreateFollowupTask.Response createOne(AgentCreateFollowupTask.Request req) {
        List<AgentCreateFollowupTask.Response> responses = AgentCreateFollowupTask.create(
            new List<AgentCreateFollowupTask.Request>{ req }
        );
        Assert.areEqual(1, responses.size(), 'One request must get one response');
        return responses[0];
    }

    /**
     * Checks that a response reports a created Task.
     * @param res Response to check
     */
    private static void assertCreated(AgentCreateFollowupTask.Response res) {
        Assert.areEqual(true, res.success, 'The request must succeed: ' + res.message);
        Assert.isNotNull(res.taskId, 'The Id of the Task must be returned');
        Assert.isTrue(String.isNotBlank(res.message), 'A success must have a message');
    }

    /**
     * Checks that a response reports no Task and names the problem.
     * @param res Response to check
     * @param problem Text the message must contain
     */
    private static void assertRefused(AgentCreateFollowupTask.Response res, String problem) {
        Assert.areEqual(false, res.success, 'The request must be refused because: ' + problem);
        Assert.isNull(res.taskId, 'A refused request must have no Task Id');
        Assert.isNotNull(res.message, 'A refused request must have a message');
        Assert.isTrue(
            res.message.containsIgnoreCase(problem),
            'The message must contain "' + problem + '": ' + res.message
        );
    }

    /**
     * Checks that the only query is static, in user mode and filtered by a bind variable.
     * @param source Source of the class without comments
     */
    private static void assertOneUserModeQuery(String source) {
        Matcher queryMatcher = Pattern.compile('(?is)\\[\\s*SELECT\\b[^\\]]*\\]').matcher(source);
        Assert.isTrue(queryMatcher.find(), 'The class must have a static SOQL query');
        String query = queryMatcher.group();
        Assert.isFalse(queryMatcher.find(), 'The class must have only one static SOQL query');
        Assert.isTrue(
            Pattern.compile('(?i)\\bFROM\\s+Account\\s+WHERE\\s+Id\\s+IN\\s*:\\s*\\w+\\s+WITH\\s+USER_MODE\\b')
                .matcher(query)
                .find(),
            'The query must filter accounts by a bind variable WITH USER_MODE: ' + query
        );
        Assert.isFalse(query.contains('\''), 'The query must have no literal text: ' + query);
    }

    /**
     * Checks that one Database.insert in user mode is the only DML and that no
     * dynamic SOQL or SOSL runs.
     * @param source Source of the class without comments
     */
    private static void assertOneUserModeInsert(String source) {
        // Quoted texts are emptied, so words of a message are not taken for code.
        String code = source.replaceAll('\'(?:[^\'\\\\]++|\\\\.)*+\'', '\'\'');
        Matcher databaseCall = Pattern.compile('(?i)\\b(?:Database|Search)\\s*\\.\\s*\\w+\\s*\\([^)]*\\)').matcher(code);
        Assert.isTrue(databaseCall.find(), 'The class must call Database.insert');
        String call = databaseCall.group();
        Assert.isFalse(databaseCall.find(), 'Database.insert must be the only Database or Search call');
        Assert.isTrue(
            Pattern.matches(
                '(?i)Database\\s*\\.\\s*insert\\s*\\(\\s*\\w+\\s*,\\s*false\\s*,\\s*AccessLevel\\.USER_MODE\\s*\\)',
                call
            ),
            'The insert must allow partial success in user mode: ' + call
        );
        Assert.isFalse(
            Pattern.compile('(?i)\\b(insert|update|upsert|delete|undelete|merge)\\s+\\w').matcher(code).find(),
            'The class must not have a DML statement'
        );
    }

    /**
     * Reads the source of the class under test, because Apex has no describe for
     * invocable annotations or for the access mode of a query.
     * @return The source with comments removed
     */
    private static String loadSourceWithoutComments() {
        List<ApexClass> found = [
            SELECT Body
            FROM ApexClass
            WHERE Name = 'AgentCreateFollowupTask' AND NamespacePrefix = NULL
        ];
        Assert.areEqual(1, found.size(), 'The source of AgentCreateFollowupTask must be readable');
        Assert.isTrue(String.isNotBlank(found[0].Body), 'The source of AgentCreateFollowupTask must not be empty');
        return found[0].Body.replaceAll('(?s)/\\*.*?\\*/', ' ').replaceAll('//[^\\n]*', ' ');
    }

    /**
     * Checks whether an annotation attribute is a literal with at least one visible character.
     * @param attributes Text between the parentheses of the annotation
     * @param attributeName Attribute to look for, such as label
     * @return True when the attribute is present and not blank
     */
    private static Boolean hasText(String attributes, String attributeName) {
        return Pattern.compile('(?i)\\b' + attributeName + '\\s*=\\s*\'\\s*[^\\s\']').matcher(attributes).find();
    }
}
