/* FUND | fund exposure | A_sources/01_Customer.sas | 202611 */
/* Keep the newest record for each customer, including opt-outs for QC. */
proc sort data=ods.customer_&month. out=work.customer_sorted;
 by cust_id descending last_update;
run;
data work.customer;
 set work.customer_sorted;
 by cust_id;
 if first.cust_id;
 if missing(cust_id) then delete;
 length clean_email $120
        clean_mobile $24
        reason $24
        age_bucket $12;
 age=intck('year',birth_dt,"&asof."d,'continuous');
 clean_email=lowcase(strip(email));
 clean_mobile=compress(mobile,,'kd');
 if not prxmatch('/^[^ @]+@[^ @]+[.][^ @]+$/',strip(clean_email))
    then email_ok='N';
 if lengthn(clean_mobile) ne 11 then sms_ok='N';
 if missing(risk_level) then risk_level=5;
 age_bucket=put(age,ageband.);
 select;
  when (missing(age)) reason='AGE_MISSING';
  when (age < &min_age.) reason='MINOR';
  when (age > &max_age.) reason='AGE_LIMIT';
  when (status ne 'ACTIVE') reason='INACTIVE';
  when (missing(branch_id)) reason='NO_BRANCH';
  otherwise reason='PASS';
 end;
 format birth_dt yymmdd10.;
 label clean_email='Validated address'
       clean_mobile='Digits only'
       risk_level='Suitability class';
run;
proc freq data=work.customer;
 tables reason*age_bucket
        email_ok*sms_ok
        segment*region / missing;
run;
proc sql;
 create table work.eligible_customer as
 select cust_id,age,status,segment,region,branch_id,
        clean_email as email,
        clean_mobile as mobile,
        email_ok,sms_ok,risk_level
 from work.customer
 where reason='PASS';
quit;

/* Reconcile this step by reason before downstream selection. */
proc sql;
 create table work.audit_01_customer as
 select reason,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(age)) as missing_measure,
        sum(age) as total_measure,
        min(age) as low_measure,
        max(age) as high_measure,
        avg(age) as avg_measure,
        std(age) as sd_measure
 from work.customer
 group by reason
 order by reason;
quit;
proc print data=work.audit_01_customer noobs;
 var reason row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
