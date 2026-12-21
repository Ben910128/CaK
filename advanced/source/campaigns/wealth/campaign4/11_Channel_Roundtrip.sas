/* Nonstandard labels and text-file round trip. */
options validvarname=any;
filename extract "&outdir./&batch._sms.txt" encoding='utf-8';
data work.imported;
 infile extract
  delimiter='09'x
  dsd truncover lrecl=32767;
 length destination $24
        offer_id $32
        send_key $80;
 input cust_id
       destination :$24.
       offer_id :$32.
       send_key :$80.;
 'Message Key'n=strip(send_key);
 channel=scan(send_key,-1,'_');
 numeric_id=input(scan(send_key,2,'_'),best32.);
run;
proc import datafile="&outdir./&batch._email.xlsx"
 out=work.imported_mail
 dbms=xlsx replace;
 sheet="Recipients";
 getnames=yes;
run;
proc sql;
 create table work.file_counts as
 select 'SMS' as channel length=8,
        count(*) as delivered
 from work.imported
 union all
 select 'EMAIL' as channel,
        count(*) as delivered
 from work.imported_mail;
quit;
data work.labels;
 length fmtname $12 type $1 start $8 label $30;
 retain fmtname 'routefmt' type 'C';
 input start $ label $;
 datalines4;
SMS Text
EMAIL Mail
;;;;
run;
proc format cntlin=work.labels;
run;
proc report data=work.file_counts nowd;
 column channel delivered;
 define channel / display format=$routefmt.;
 define delivered / analysis sum;
run;
filename extract clear;
options validvarname=v7;
%macro split_queue(prefix);
 %local k;
 %do k=1 %to 2;
   data work.&prefix.&k.;
    set work.imported;
    if mod(cust_id,2)=&k.-1;
   run;
 %end;
%mend;
%split_queue(part);
