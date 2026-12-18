/**
 * Finds lost opportunities by reason with bind variables.
 */
public inherited sharing class LossReasonQuery {
    /**
     * Returns the opportunities lost for one reason.
     * @param reason a Loss_Reason__c value typed by the user
     * @return matching opportunities
     */
    public static List<Opportunity> byReason(String reason) {
        Map<String, Object> binds = new Map<String, Object>{ 'reason' => reason };
        return Database.queryWithBinds(
            'SELECT Id, Name FROM Opportunity WHERE Loss_Reason__c = :reason',
            binds,
            AccessLevel.USER_MODE
        );
    }
}
