/**
 * Logic for AccountTrigger: rates Accounts by annual revenue, using the
 * configured revenue bands.
 */
public with sharing class AccountTriggerHandler {
    /**
     * Sets Rating to the one of the revenue band each Account is in, as chosen by
     * AccountRatingBands. Any Rating set by hand is replaced. When no bands are
     * configured, Rating stays as it is. Call it from a before trigger: it changes
     * the records in memory only.
     * @param accounts Accounts being inserted or updated (Trigger.new)
     */
    public static void setRating(List<Account> accounts) {
        for (Account acc : accounts) {
            Account_Rating_Band__mdt band = AccountRatingBands.findBand(acc.AnnualRevenue);
            if (band != null) {
                acc.Rating = band.Rating__c;
            }
        }
    }
}
